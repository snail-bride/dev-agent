# 하모하모 앱 배포 서버: 서명된 APK 하나만 내보내는 nginx. CI가 빌드 전에 hamohamo/를 채운다.
# 이미지는 GHCR에 공개되므로 비밀(서명 키 등)을 넣지 않는다. apps.hahamomo.com/hamohamo/에 붙는다.
FROM nginxinc/nginx-unprivileged:1.27-alpine
LABEL org.opencontainers.image.source=https://github.com/snail-bride/dev-agent
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY hamohamo/ /usr/share/nginx/html/hamohamo/
EXPOSE 8080
