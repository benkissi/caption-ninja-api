FROM rabbitmq:3.13-management-alpine

# Accept Erlang cookie as build argument
ARG RABBITMQ_ERLANG_COOKIE=changeme

# Set the Erlang cookie with correct permissions
RUN echo "${RABBITMQ_ERLANG_COOKIE}" > /var/lib/rabbitmq/.erlang.cookie \
    && chmod 400 /var/lib/rabbitmq/.erlang.cookie \
    && chown rabbitmq:rabbitmq /var/lib/rabbitmq/.erlang.cookie
