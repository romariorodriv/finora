FROM python:3.11-slim
WORKDIR /srv
COPY agent_service/api/requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY agent_service /srv/agent_service
RUN useradd -m agent
USER agent
CMD ["uvicorn","agent_service.api.main:create_app","--factory","--host","0.0.0.0","--port","8080","--no-access-log"]
