FROM python:3.12-alpine

# Create unprivileged non-root user
RUN adduser -D -u 65534 -g 65534 sandboxuser

WORKDIR /workspace
USER 65534:65534

CMD ["python3", "-I"]
