FROM node:22-alpine@sha256:4e5e4d771c83a7427bf92fa7706b43a3bb0e0374ff2583319a4af2e46e05e694

ENV NODE_ENV=production
WORKDIR /app
COPY package.json signing.js server.js ./
USER node
EXPOSE 8080
CMD ["node", "server.js"]
