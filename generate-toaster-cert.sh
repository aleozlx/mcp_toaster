#!/bin/bash

# Generate Toaster MCP Server Certificate Script
# This script creates a server certificate signed by the root CA

set -e  # Exit on any error

echo "=== Generating Toaster MCP Server Certificate ==="

# Configuration
SERVER_NAME="toaster-mcp"
DAYS_VALID=365
KEY_SIZE=2048

# Paths
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CA_CERT="../ca-cert.pem"
CA_KEY="../ca-key.pem"
SERVER_KEY="${SCRIPT_DIR}/${SERVER_NAME}-server.key"
SERVER_CSR="${SCRIPT_DIR}/${SERVER_NAME}-server.csr"
SERVER_CERT="${SCRIPT_DIR}/${SERVER_NAME}-server.crt"
SERVER_PEM="${SCRIPT_DIR}/${SERVER_NAME}-server.pem"

# Step 1: Generate private key for the server
echo "Step 1: Generating private key..."
openssl genrsa -out "${SERVER_KEY}" ${KEY_SIZE}
echo "✓ Private key generated: ${SERVER_KEY}"

# Step 2: Create certificate signing request (CSR)
echo -e "\nStep 2: Creating certificate signing request..."
openssl req -new \
    -key "${SERVER_KEY}" \
    -out "${SERVER_CSR}" \
    -subj "/C=US/ST=State/L=City/O=Toaster MCP/CN=toaster-mcp.local/emailAddress=admin@toaster-mcp.local"
echo "✓ CSR created: ${SERVER_CSR}"

# Step 3: Create extensions file for server certificate
echo -e "\nStep 3: Creating certificate extensions..."
cat > "${SCRIPT_DIR}/server-extensions.cnf" << EOF
basicConstraints=CA:FALSE
keyUsage = digitalSignature, nonRepudiation, keyEncipherment, dataEncipherment
subjectAltName = @alt_names

[alt_names]
DNS.1 = toaster-mcp.local
DNS.2 = localhost
DNS.3 = toaster.local
IP.1 = 127.0.0.1
IP.2 = ::1
IP.3 = 10.1.1.75
EOF
echo "✓ Extensions file created: server-extensions.cnf"

# Step 4: Sign the certificate with the root CA
echo -e "\nStep 4: Signing certificate with root CA..."
openssl x509 -req \
    -in "${SERVER_CSR}" \
    -CA "${CA_CERT}" \
    -CAkey "${CA_KEY}" \
    -CAcreateserial \
    -out "${SERVER_CERT}" \
    -days ${DAYS_VALID} \
    -sha256 \
    -extfile "${SCRIPT_DIR}/server-extensions.cnf"
echo "✓ Certificate signed: ${SERVER_CERT}"

# Step 5: Create combined PEM file (certificate + key)
echo -e "\nStep 5: Creating combined PEM file..."
cat "${SERVER_CERT}" "${SERVER_KEY}" > "${SERVER_PEM}"
echo "✓ Combined PEM created: ${SERVER_PEM}"

# Step 6: Verify the certificate
echo -e "\nStep 6: Verifying certificate..."
openssl verify -CAfile "${CA_CERT}" "${SERVER_CERT}"

# Step 7: Display certificate details
echo -e "\n=== Certificate Details ==="
openssl x509 -in "${SERVER_CERT}" -noout -text | grep -E "Subject:|Issuer:|Not Before|Not After|DNS:|IP Address"

# Clean up CSR and extensions file
rm -f "${SERVER_CSR}" "${SCRIPT_DIR}/server-extensions.cnf"

echo -e "\n=== Certificate Generation Complete ==="
echo "Generated files:"
echo "  - Private Key: ${SERVER_KEY}"
echo "  - Certificate: ${SERVER_CERT}"
echo "  - Combined PEM: ${SERVER_PEM}"
echo ""
echo "To use with your HTTPS server:"
echo "  - Use ${SERVER_CERT} as the certificate file"
echo "  - Use ${SERVER_KEY} as the private key file"
echo "  - Or use ${SERVER_PEM} if your server needs a combined file"