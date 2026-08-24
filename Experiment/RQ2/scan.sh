#!/bin/bash
# =============================================================
# RQ1 Scan Script
# ./scan.sh SSL-B SSL-B.Dockerfile "openssl|libssl"
# =============================================================

set -e

TEST_ID="$1"
DOCKERFILE="$2"
GREP_PATTERN="$3"

if [ -z "$TEST_ID" ] || [ -z "$DOCKERFILE" ] || [ -z "$GREP_PATTERN" ]; then
    echo "Usage: ./scan.sh <test-id> <dockerfile-path> <grep-pattern>"
    echo ""
    echo "Examples:"
    echo "  ./scan.sh SSL-B SSL-B.Dockerfile \"openssl|libssl\""
    echo "  ./scan.sh RED-B RED-B.Dockerfile \"redis\""
    echo "  ./scan.sh FLK-B FLK-B.Dockerfile \"flask\""
    echo "  ./scan.sh PIL-B PIL-B.Dockerfile \"pillow|Pillow\""
    echo "  ./scan.sh EXP-B EXP-B.Dockerfile \"express\""
    echo "  ./scan.sh BCR-B BCR-B.Dockerfile \"bcrypt\""
    echo "  ./scan.sh SOC-B SOC-B.Dockerfile \"socat\""
    echo "  ./scan.sh IPF-B IPF-B.Dockerfile \"iperf\""
    exit 1
fi

TAG="rq1-$(echo $TEST_ID | tr '[:upper:]' '[:lower:]')"
RESULTS_DIR="./results/${TEST_ID}"
mkdir -p "$RESULTS_DIR"
LOG_FILE="$RESULTS_DIR/scan-output.log"

# Send all output to both console and log file
exec > >(tee "$LOG_FILE") 2>&1

echo ""
echo "========================================"
echo "  RQ1 Scan: ${TEST_ID}"
echo "  Package filter: ${GREP_PATTERN}"
echo "  Date: $(date)"
echo "========================================"
echo ""

# --- Build ---
echo "[1/6] Building image: ${TAG}"
docker build -f "$DOCKERFILE" -t "$TAG" . 2>&1 | tail -3
echo ""

# --- Syft SBOM ---
echo "[2/6] Running Syft (SBOM generation)"
syft "$TAG" -o json > "$RESULTS_DIR/syft.json" 2>/dev/null
syft "$TAG" -o table > "$RESULTS_DIR/syft-table.txt" 2>/dev/null
echo ""

# --- Grype ---
echo "[3/6] Running Grype (vulnerability scan)"
grype "$TAG" -o json > "$RESULTS_DIR/grype.json" 2>/dev/null
grype "$TAG" -o table > "$RESULTS_DIR/grype-table.txt" 2>/dev/null
echo ""

# --- Trivy ---
echo "[4/6] Running Trivy (vulnerability scan)"
trivy image "$TAG" --format json > "$RESULTS_DIR/trivy.json" 2>/dev/null
trivy image "$TAG" --quiet > "$RESULTS_DIR/trivy-table.txt" 2>/dev/null
echo ""

# --- Docker History ---
echo "[5/6] Running docker history"
docker history "$TAG" --no-trunc > "$RESULTS_DIR/docker-history.txt" 2>/dev/null
echo ""

# --- Summary ---
echo "[6/6] Summary for spreadsheet recording"
echo ""
echo "========================================"
echo "  RESULTS: ${TEST_ID}"
echo "========================================"
echo ""

echo "--- D1: Package Detection ---"
echo "Syft:"
grep -i -E "$GREP_PATTERN" "$RESULTS_DIR/syft-table.txt" || echo "  NOT DETECTED"
echo ""
echo "Trivy:"
trivy image "$TAG" --quiet 2>/dev/null | grep -i -E "$GREP_PATTERN" || echo "  NOT DETECTED"
echo ""

echo "--- D2: Detection Mechanism ---"
echo "Syft types found:"
grep -i -E "$GREP_PATTERN" "$RESULTS_DIR/syft-table.txt" | awk '{print $NF}' | sort -u || echo "  N/A"
echo ""
echo "Trivy types found:"
grep '"Type":' "$RESULTS_DIR/trivy.json" | sed 's/.*"Type": *"//;s/".*//' | sort -u || echo "  N/A"
echo ""

echo "--- D3: Vulnerability Detection ---"
GRYPE_CVES=$(grep -i -E "$GREP_PATTERN" "$RESULTS_DIR/grype-table.txt" 2>/dev/null || true)
GRYPE_COUNT=$(echo "$GRYPE_CVES" | grep -c . 2>/dev/null || echo "0")
if [ -z "$GRYPE_CVES" ]; then GRYPE_COUNT=0; fi
echo "Grype CVEs (${GRYPE_COUNT} found):"
if [ "$GRYPE_COUNT" -gt 0 ]; then
    echo "$GRYPE_CVES" | nl -ba
else
    echo "  NO CVEs"
fi
echo ""
TRIVY_CVES=$(trivy image "$TAG" --quiet 2>/dev/null | grep -i -E "$GREP_PATTERN" || true)
TRIVY_COUNT=$(echo "$TRIVY_CVES" | grep -c . 2>/dev/null || echo "0")
if [ -z "$TRIVY_CVES" ]; then TRIVY_COUNT=0; fi
echo "Trivy CVEs (${TRIVY_COUNT} found):"
if [ "$TRIVY_COUNT" -gt 0 ]; then
    echo "$TRIVY_CVES" | nl -ba
else
    echo "  NO CVEs"
fi
echo ""

echo "--- D4: Forensic Traceability ---"
echo "Docker history (relevant lines):"
grep -i -E "$GREP_PATTERN|wget|curl|git clone|COPY|make" "$RESULTS_DIR/docker-history.txt" | head -5 || echo "  Nothing relevant"
echo ""

echo "========================================"
echo "  Raw output saved to: ${RESULTS_DIR}/"
echo "  Console log saved to: ${LOG_FILE}"
echo "========================================"
echo ""
echo "Files:"
ls -la "$RESULTS_DIR/"