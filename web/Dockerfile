# syntax=docker/dockerfile:1
FROM node:22-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# Runtime: nginx running as a non-root user, serving the built files and forwarding /api/* to the API
FROM nginxinc/nginx-unprivileged:1.27-alpine AS runtime
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=0755 40-api-key.sh /docker-entrypoint.d/40-api-key.sh
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8080
