FROM python:3.11-slim
WORKDIR /app
COPY signoff/ signoff/
COPY tools/ tools/
COPY tests/ tests/
COPY examples/ examples/
ENV PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python3", "-B", "-m", "signoff"]
CMD ["--policy", "examples/desk.json"]
