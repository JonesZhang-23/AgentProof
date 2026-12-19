#!/bin/sh
set -eu
install -o mysql -g mysql -m 0600 /private-tls/server.key /run/mysqld/agentproof.key
install -o mysql -g mysql -m 0644 /private-tls/server.pem /run/mysqld/agentproof.pem
exec /usr/local/bin/docker-entrypoint.sh mysqld --require-secure-transport=ON   --ssl-ca=/tls/agentproof-ca.pem --ssl-cert=/run/mysqld/agentproof.pem --ssl-key=/run/mysqld/agentproof.key
