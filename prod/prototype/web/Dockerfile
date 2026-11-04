FROM node:22-slim AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
COPY index.html vite.config.js ./
COPY src ./src
RUN npm run build

FROM caddy:2.10
COPY --from=build /web/dist /srv
COPY Caddyfile /etc/caddy/Caddyfile
