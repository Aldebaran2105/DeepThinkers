#!/bin/bash
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y ca-certificates curl docker.io docker-compose-v2 git jq unzip
systemctl enable --now docker

# Install the official AWS CLI v2 bundle; the EC2 instance role supplies credentials.
curl --fail --location --silent --show-error \
  https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip \
  --output /tmp/awscliv2.zip
unzip -q /tmp/awscliv2.zip -d /tmp
/tmp/aws/install --update
rm -rf /tmp/aws /tmp/awscliv2.zip

# Ubuntu AWS images normally ship SSM Agent; enable it if present.
if systemctl list-unit-files | grep -q '^amazon-ssm-agent\.service'; then
  systemctl enable --now amazon-ssm-agent
elif command -v snap >/dev/null 2>&1 && snap list amazon-ssm-agent >/dev/null 2>&1; then
  snap start amazon-ssm-agent
fi

docker --version
docker compose version
aws --version
