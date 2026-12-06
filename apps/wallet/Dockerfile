FROM node:22-alpine AS build

ARG VITE_WALLET_BANK_DEMO=1
ENV VITE_WALLET_BANK_DEMO=${VITE_WALLET_BANK_DEMO}

WORKDIR /repo
COPY contracts ./contracts
COPY apps/wallet/package.json apps/wallet/package-lock.json ./apps/wallet/

WORKDIR /repo/apps/wallet
RUN npm ci

COPY apps/wallet ./
RUN npm run build

FROM nginx:alpine
COPY --from=build /repo/apps/wallet/dist /usr/share/nginx/html
RUN printf 'server {\n  listen 80;\n  root /usr/share/nginx/html;\n  index index.html;\n  location / {\n    try_files $uri $uri/ /index.html;\n  }\n}\n' > /etc/nginx/conf.d/default.conf

EXPOSE 80
