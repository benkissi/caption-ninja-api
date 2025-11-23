FROM rabbitmq:3.13-management-alpine

# Bake in the Erlang cookie with correct permissions
RUN echo 'SWQOKODSQALRPCLNMEQG43VXMUI2TVLBKNSM37CVLQDJVZW' > /var/lib/rabbitmq/.erlang.cookie \
    && chmod 400 /var/lib/rabbitmq/.erlang.cookie \
    && chown rabbitmq:rabbitmq /var/lib/rabbitmq/.erlang.cookie
