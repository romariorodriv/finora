FROM python:3.11-slim
WORKDIR /srv
COPY agent_service/requirements.txt .
COPY agent_service/api/requirements.txt api-requirements.txt
RUN pip install --no-cache-dir -r requirements.txt -r api-requirements.txt && playwright install --with-deps chromium
COPY agent_service /srv/agent_service
RUN useradd -m agent
ENV PLAYWRIGHT_BROWSERS_PATH=/root/.cache/ms-playwright
RUN mv /root/.cache/ms-playwright /opt/playwright && chmod -R a+rX /opt/playwright
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
USER agent
CMD ["uvicorn","agent_service.main:app","--host","0.0.0.0","--port","8001","--no-access-log"]
