# 채팅 화면(web/)과 에이전트 API(app/)를 한 이미지로 만든다. 같은 주소에서 나가야
# chat.hahamomo.com 앞의 oauth2-proxy 하나로 로그인과 X-Forwarded-Email이 이어진다.

FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PIP_NO_CACHE_DIR=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirement.txt .
RUN pip install -r requirement.txt
COPY app/ app/
COPY --from=web /web/dist web/dist

RUN useradd -u 10001 -m app
USER 10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
