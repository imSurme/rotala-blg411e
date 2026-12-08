# Rotala frontend image for the local stack (docker-compose.yml): the production build, served
# by nginx, which runs as a normal user and listens on port 8080. Render builds the same files
# from frontend/ (render.yaml), so the demo's local fallback runs the same release (NFR-06, R-01).
# Build from the repository root: docker build frontend
FROM node:24-alpine AS build

WORKDIR /app

# Dependencies first, so this layer is cached until package.json or package-lock.json changes.
COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.30-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 8080
