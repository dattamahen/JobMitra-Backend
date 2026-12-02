FROM python:3.11-slim

WORKDIR /app

# Install system dependencies required by Playwright/Chromium
RUN apt-get update && apt-get install -y \
    libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
    libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 \
    libgbm1 libasound2 libpango-1.0-0 libcairo2 libx11-6 libxext6 \
    fonts-liberation wget --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
# Install google-genai first, then the rest — avoids namespace conflict with google-auth
RUN pip install --no-cache-dir google-genai>=1.0.0 && \
    pip install --no-cache-dir -r requirements.txt && \
    playwright install chromium

COPY . .

# Remove any stale bytecode that could shadow the local email_constants package
RUN find /app -name "*.pyc" -delete && find /app -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
# Verify email_constants resolves from /app, not a pip namespace package
RUN python -c "import email_constants; import os; assert '/app' in os.path.abspath(email_constants.__file__), f'Wrong location: {email_constants.__file__}'"

CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080}"]
