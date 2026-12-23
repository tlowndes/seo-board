FROM python:3.13-slim
WORKDIR /app
RUN useradd --system --no-create-home app
COPY server.py store.py google_api.py clarity_api.py ./
RUN mkdir -p /app/shares /app/data && chown app /app/shares /app/data
COPY public ./public
ENV SEO_BOARD_HOST=0.0.0.0 SEO_BOARD_PORT=8080 PYTHONUNBUFFERED=1
USER app
EXPOSE 8080
CMD ["python", "-I", "-c", "import sys; sys.path.insert(0, '/app'); import runpy; runpy.run_path('/app/server.py', run_name='__main__')"]
