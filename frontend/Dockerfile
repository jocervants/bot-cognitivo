FROM node:22-alpine AS builder
WORKDIR /srv
COPY package.json ./
RUN npm install
COPY . .
RUN npm run build

FROM node:22-alpine AS runner
WORKDIR /srv
ENV NODE_ENV=production
COPY --from=builder /srv/.next ./.next
COPY --from=builder /srv/node_modules ./node_modules
COPY --from=builder /srv/package.json ./package.json
COPY --from=builder /srv/next.config.ts ./next.config.ts
EXPOSE 3000
CMD ["npm", "start"]
