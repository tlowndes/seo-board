FROM python:3.13-slim
WORKDIR /app
RUN useradd --system --no-create-home app
COPY server.py ./
RUN mkdir -p /app/shares && chown app /app/shares
COPY public ./public
ENV SEO_BOARD_HOST=0.0.0.0 SEO_BOARD_PORT=8080 PYTHONUNBUFFERED=1
USER app
EXPOSE 8080
CMD ["python", "-I", "server.py"]
