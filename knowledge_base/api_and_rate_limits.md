# API and Rate Limits

## Request limits by plan

Starter allows 60 API requests per minute. Pro allows 600 API requests per minute. Enterprise limits are defined in the customer's agreement.

## Handling HTTP 429 responses

When the API returns HTTP 429, pause requests and honor the `Retry-After` header when present. If it is absent, retry with exponential backoff and jitter. Avoid immediate retry loops.

## Webhook delivery retries

CloudPulse retries failed webhook deliveries up to five times with exponential backoff. Endpoints should respond promptly with a 2xx response and handle duplicate deliveries idempotently. Review the delivery history for the latest attempt and response.

## API key rotation

Organization admins can create a replacement API key in Settings → Developer → API keys. Deploy the new key to clients, verify requests succeed, then revoke the old key. Never send API keys in support tickets or expose them in logs.
