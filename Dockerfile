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
# 기본은 127.0.0.1: 같은 파드의 oauth2-proxy만 닿게 한다. 앱은 X-Forwarded-Email을 사용자 email로 믿으므로
# 프록시를 건너뛴 요청이 오면 안 된다(room-climate와 같은 구성). 로컬이나 CI에서는 HOST=0.0.0.0으로 연다.
ENV HOST=127.0.0.1
CMD ["sh", "-c", "exec uvicorn app.main:app --host \"$HOST\" --port 8000"]
