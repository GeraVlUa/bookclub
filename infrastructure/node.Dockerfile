# syntax=docker/dockerfile:1

# Development image for the mini app's Vite server. Source is bind-mounted, so Vite reloads on
# edits the same way uvicorn does in the Python image. Only the dependencies are baked in;
# node_modules stays inside the container (see the anonymous volume in docker-compose.yml)
# because the host's copy is built for the host's platform and would break here.
FROM node:24-slim

WORKDIR /build/app

COPY app/package.json app/package-lock.json ./
RUN npm ci

EXPOSE 5173
# --host makes Vite listen on every interface; without it the port is unreachable from outside
# the container. The API's address comes from API_URL, set in docker-compose.yml.
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0", "--port", "5173"]
