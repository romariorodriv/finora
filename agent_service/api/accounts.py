"""Session persistence and Google account linking on the existing tables."""
from .security import digest, matches, random_token, valid_token


class AccountSession(str):
    def __new__(cls, token, created):
        result = super().__new__(cls, token)
        result.created = created
        return result


class AccountError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status


def invalid():
    return AccountError("GOOGLE_FLOW_INVALID")


def cookie_parts(cookie):
    state, sep, browser = (cookie or "").partition(".")
    if not sep or not valid_token(state) or not valid_token(browser):
        raise invalid()
    return state, browser


class Accounts:
    def __init__(self, db, google):
        self.db, self.google = db, google

    def profile(self, token):
        if not valid_token(token):
            return None
        with self.db.tx() as conn:
            return conn.execute("""
                SELECT u.id AS "userId", u.name, u.email, u.role
                FROM account_sessions s JOIN app_users u ON s.user_id=u.id
                WHERE s.token_hash=%s AND s.expires_at>now()
            """, (digest(token),)).fetchone()

    def revoke(self, token):
        if valid_token(token):
            with self.db.tx() as conn:
                conn.execute("DELETE FROM account_sessions WHERE token_hash=%s", (digest(token),))

    def start(self):
        state, browser, nonce, verifier = [random_token() for _ in range(4)]
        url = self.google.authorization_url(state, nonce, verifier)
        with self.db.tx() as conn:
            conn.execute("DELETE FROM account_sessions WHERE expires_at<=now()")
            conn.execute("DELETE FROM google_auth_flows WHERE expires_at<now()-interval '1 hour'")
            conn.execute("""
                INSERT INTO google_auth_flows
                (state_hash,browser_hash,nonce_hash,encrypted_verifier,expires_at,link_attempts,version)
                VALUES (%s,%s,%s,%s,now()+interval '10 minutes',0,0)
            """, (digest(state), digest(browser), digest(nonce), self.google.encrypt(verifier)))
        return url, state + "." + browser

    def _bound(self, conn, cookie, state=None):
        cookie_state, browser = cookie_parts(cookie)
        if state is not None and cookie_state != state:
            raise invalid()
        flow = conn.execute("""
            SELECT * FROM google_auth_flows WHERE state_hash=%s
            AND completed_at IS NULL AND expires_at>clock_timestamp() FOR UPDATE
        """, (digest(cookie_state),)).fetchone()
        if not flow or not matches(flow["browser_hash"], browser):
            raise invalid()
        return flow

    @staticmethod
    def _issue(conn, user_id):
        token = random_token()
        conn.execute("""
            INSERT INTO account_sessions (token_hash,user_id,created_at,expires_at)
            VALUES (%s,%s,now(),now()+interval '8 hours')
        """, (digest(token), user_id))
        return token

    def callback(self, code, state, cookie, error):
        if not valid_token(state):
            raise invalid()
        # Consume the flow in a separate committed transaction before exchanging a code.
        with self.db.tx() as conn:
            flow = self._bound(conn, cookie, state)
            if flow["consumed_at"] is not None:
                raise invalid()
            conn.execute("UPDATE google_auth_flows SET consumed_at=now(),version=version+1 WHERE state_hash=%s",
                         (flow["state_hash"],))
        if error:
            raise AccountError("GOOGLE_CANCELLED")
        if not code or len(code) > 4096:
            raise invalid()
        try:
            subject, email, name = self.google.identity(code, self.google.decrypt(flow["encrypted_verifier"]),
                                                        flow["nonce_hash"])
        except Exception:
            raise AccountError("GOOGLE_IDENTITY_INVALID", 401) from None
        with self.db.tx() as conn:
            flow = self._bound(conn, cookie, state)
            known = conn.execute("SELECT id FROM app_users WHERE google_subject=%s", (subject,)).fetchone()
            created = not bool(known)
            if not known:
                existing = conn.execute("SELECT id,google_subject FROM app_users WHERE lower(email)=%s FOR UPDATE",
                                        (email,)).fetchone()
                if existing:
                    if existing["google_subject"] is not None:
                        raise AccountError("GOOGLE_LINK_CONFLICT", 409)
                    conn.execute("""
                        UPDATE google_auth_flows SET link_user_id=%s,google_subject=%s,google_email=%s,
                        google_name=%s,version=version+1 WHERE state_hash=%s
                    """, (existing["id"], subject, email, name, flow["state_hash"]))
                    return None
                import bcrypt
                password = bcrypt.hashpw(random_token().encode(), bcrypt.gensalt()).decode()
                known = conn.execute("""
                    INSERT INTO app_users(name,email,password_hash,created_at,role,google_subject,google_linked_at)
                    VALUES (%s,%s,%s,now(),'USER',%s,now()) RETURNING id
                """, (name, email, password, subject)).fetchone()
            conn.execute("UPDATE google_auth_flows SET completed_at=now(),version=version+1 WHERE state_hash=%s",
                         (flow["state_hash"],))
            return AccountSession(self._issue(conn, known["id"]), created)

    def link(self, cookie, password):
        import bcrypt
        error = None
        token = None
        with self.db.tx() as conn:
            flow = self._bound(conn, cookie)
            if (flow["consumed_at"] is None or flow["link_user_id"] is None
                    or not flow["google_subject"] or flow["link_attempts"] >= 5):
                raise invalid()
            user = conn.execute("SELECT * FROM app_users WHERE id=%s FOR UPDATE",
                                (flow["link_user_id"],)).fetchone()
            if not user:
                raise invalid()
            conn.execute("UPDATE google_auth_flows SET link_attempts=link_attempts+1,version=version+1 WHERE state_hash=%s",
                         (flow["state_hash"],))
            attempts = conn.execute("""
                SELECT coalesce(sum(link_attempts),0) AS attempts FROM google_auth_flows
                WHERE link_user_id=%s AND expires_at>now()-interval '50 minutes'
            """, (user["id"],)).fetchone()["attempts"]
            if attempts > 10:
                error = AccountError("GOOGLE_LINK_RATE_LIMIT", 429)
            else:
                try:
                    # BCrypt historically uses at most 72 bytes; reject longer proofs.
                    proof = password.encode("utf-8")
                    verified = len(proof) <= 72 and bcrypt.checkpw(proof, user["password_hash"].encode())
                except (ValueError, AttributeError):
                    verified = False
                if not verified:
                    error = AccountError("GOOGLE_LINK_PROOF_REQUIRED", 401)
                elif (user["google_subject"] is not None or user["email"].lower() != flow["google_email"]
                      or conn.execute("SELECT id FROM app_users WHERE google_subject=%s",
                                      (flow["google_subject"],)).fetchone()):
                    error = AccountError("GOOGLE_LINK_CONFLICT", 409)
                else:
                    conn.execute("UPDATE app_users SET google_subject=%s,google_linked_at=now() WHERE id=%s",
                                 (flow["google_subject"], user["id"]))
                    conn.execute("UPDATE google_auth_flows SET completed_at=now(),version=version+1 WHERE state_hash=%s",
                                 (flow["state_hash"],))
                    token = self._issue(conn, user["id"])
        # Failed proofs must commit their attempt counters.
        if error:
            raise error
        return token
