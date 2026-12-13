#!/usr/bin/env bash
# Idempotent host deploy: resource group, registry, content safety, container app.
# Prints mcp_url and mcp_token for the agent deploy step. Does not create the
# GitHub OIDC application.
set -euo pipefail

RG="rg-triage-demo"
APP="triage-api"
ENV_NAME="triage-env"
ACR_NAME="${ACR_NAME:?Set ACR_NAME to a globally unique registry name}"
SAFETY_NAME="triage-content-safety"
FOUNDRY_ACCOUNT="${FOUNDRY_ACCOUNT:?Set FOUNDRY_ACCOUNT to the Foundry resource name}"
FOUNDRY_RG="${FOUNDRY_RG:?Set FOUNDRY_RG to the resource group that holds the Foundry account}"
IMAGE_TAG="${IMAGE_TAG:-$(git rev-parse --short HEAD)}"

LOCATION="$(az cognitiveservices account show \
  --name "$FOUNDRY_ACCOUNT" \
  --resource-group "$FOUNDRY_RG" \
  --query location -o tsv)"

az group create --name "$RG" --location "$LOCATION" --output none

if ! az acr show --name "$ACR_NAME" --resource-group "$RG" >/dev/null 2>&1; then
  az acr create --name "$ACR_NAME" --resource-group "$RG" --sku Basic --output none
fi

if ! az cognitiveservices account show --name "$SAFETY_NAME" --resource-group "$RG" >/dev/null 2>&1; then
  az cognitiveservices account create \
    --name "$SAFETY_NAME" \
    --resource-group "$RG" \
    --location "$LOCATION" \
    --kind ContentSafety \
    --sku F0 \
    --yes \
    --output none
fi

if ! az containerapp env show --name "$ENV_NAME" --resource-group "$RG" >/dev/null 2>&1; then
  az containerapp env create --name "$ENV_NAME" --resource-group "$RG" --location "$LOCATION" --output none
fi

LOGIN_SERVER="$(az acr show --name "$ACR_NAME" --resource-group "$RG" --query loginServer -o tsv)"
IMAGE="${LOGIN_SERVER}/triage:${IMAGE_TAG}"

az acr login --name "$ACR_NAME"
docker build -t "$IMAGE" .
docker push "$IMAGE"

if ! az containerapp show --name "$APP" --resource-group "$RG" >/dev/null 2>&1; then
  az containerapp create \
    --name "$APP" \
    --resource-group "$RG" \
    --environment "$ENV_NAME" \
    --image "mcr.microsoft.com/azuredocs/containerapps-helloworld:latest" \
    --target-port 80 \
    --ingress external \
    --min-replicas 0 \
    --max-replicas 1 \
    --cpu 0.5 \
    --memory 1.0Gi \
    --system-assigned \
    --output none
fi

PRINCIPAL="$(az containerapp show --name "$APP" --resource-group "$RG" --query identity.principalId -o tsv)"
ACR_ID="$(az acr show --name "$ACR_NAME" --resource-group "$RG" --query id -o tsv)"
FOUNDRY_ID="$(az cognitiveservices account show --name "$FOUNDRY_ACCOUNT" --resource-group "$FOUNDRY_RG" --query id -o tsv)"
SAFETY_ID="$(az cognitiveservices account show --name "$SAFETY_NAME" --resource-group "$RG" --query id -o tsv)"

az role assignment create --assignee "$PRINCIPAL" --role AcrPull --scope "$ACR_ID" --output none || true
az role assignment create --assignee "$PRINCIPAL" --role "Cognitive Services OpenAI User" --scope "$FOUNDRY_ID" --output none || true
# OpenAI User cannot call agents. Foundry User includes agents/write.
az role assignment create --assignee "$PRINCIPAL" --role "Foundry User" --scope "$FOUNDRY_ID" --output none || true
az role assignment create --assignee "$PRINCIPAL" --role "Cognitive Services User" --scope "$SAFETY_ID" --output none || true

MCP_TOKEN="$(openssl rand -hex 32)"
SAFETY_ENDPOINT="$(az cognitiveservices account show --name "$SAFETY_NAME" --resource-group "$RG" --query properties.endpoint -o tsv)"

az containerapp secret set \
  --name "$APP" \
  --resource-group "$RG" \
  --secrets "mcp-token=${MCP_TOKEN}" \
  --output none

az containerapp registry set \
  --name "$APP" \
  --resource-group "$RG" \
  --server "$LOGIN_SERVER" \
  --identity system \
  --output none

az containerapp update \
  --name "$APP" \
  --resource-group "$RG" \
  --image "$IMAGE" \
  --cpu 0.5 \
  --memory 1.0Gi \
  --min-replicas 0 \
  --max-replicas 1 \
  --set-env-vars \
    TRIAGE_RUNTIME=foundry \
    FOUNDRY_PROJECT_ENDPOINT="${FOUNDRY_PROJECT_ENDPOINT}" \
    FOUNDRY_MODEL="${FOUNDRY_MODEL}" \
    FOUNDRY_AGENT_NAME=triage-orchestrator \
    CONTENT_SAFETY_ENDPOINT="${SAFETY_ENDPOINT}" \
    TRIAGE_MCP_TOKEN=secretref:mcp-token \
  --output none

FQDN="$(az containerapp show --name "$APP" --resource-group "$RG" --query properties.configuration.ingress.fqdn -o tsv)"
az containerapp ingress update \
  --name "$APP" \
  --resource-group "$RG" \
  --target-port 8000 \
  --type external \
  --output none

echo "mcp_url=https://${FQDN}/mcp"
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
  echo "::add-mask::${MCP_TOKEN}"
  echo "mcp_url=https://${FQDN}/mcp" >> "$GITHUB_OUTPUT"
  echo "mcp_token=${MCP_TOKEN}" >> "$GITHUB_OUTPUT"
fi
