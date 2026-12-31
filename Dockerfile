FROM python:3.13-slim
WORKDIR /app
RUN pip install --no-cache-dir PyPDF2==3.0.1 "pandas>=2.0,<4" wordninja==2.0.0 "Flask>=3.0,<4" "pycryptodome>=3.20"
COPY pipeline pipeline
COPY webapp webapp
COPY run_pipeline.py .
COPY data data
COPY papers papers
RUN useradd --create-home app && chown -R app data papers
USER app
ENV HOST=0.0.0.0 PORT=5000 PYTHONUNBUFFERED=1
EXPOSE 5000
CMD ["python", "-m", "webapp.app"]
