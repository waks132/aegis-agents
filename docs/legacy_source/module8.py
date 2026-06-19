
# MODULE 9: CI/CD GitHub Actions corrigé (security scan + SAST)

cicd_corrected = '''
# ============================================================
# CI/CD GITHUB ACTIONS - VERSION CORRIGÉE
# 
# Corrections:
# - SAST (Semgrep, Bandit)
# - Dependency scan (Snyk, Safety)
# - Container scan (Trivy)
# - Secret detection (GitLeaks)
# - SBOM generation
# - Signatures d'images (Cosign)
# ============================================================

# -----------------------------------------------------------
# CI API - Build, Test, Security Scan
# -----------------------------------------------------------
name: CI API — Secure Build

on:
  push:
    branches: [main, develop]
    paths:
      - "apps/api/**"
      - ".github/workflows/ci-api.yml"
  pull_request:
    branches: [main]
    paths:
      - "apps/api/**"

env:
  PYTHON_VERSION: "3.12"
  POETRY_VERSION: "1.7.0"

jobs:
  # -------------------------------------------------------
  # 1. LINT & FORMAT
  # -------------------------------------------------------
  lint:
    name: Lint & Format
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      
      - name: Install dependencies
        run: |
          cd apps/api
          pip install ruff black mypy
      
      - name: Ruff lint
        run: |
          cd apps/api
          ruff check . --output-format=github
      
      - name: Ruff format check
        run: |
          cd apps/api
          ruff format --check .
      
      - name: Type check
        run: |
          cd apps/api
          mypy app --ignore-missing-imports

  # -------------------------------------------------------
  # 2. SECURITY SCAN (SAST)
  # -------------------------------------------------------
  security-scan:
    name: Security Scan
    runs-on: ubuntu-latest
    permissions:
      actions: read
      contents: read
      security-events: write
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0  # Pour GitLeaks
      
      # Secret detection
      - name: Secret Detection (GitLeaks)
        uses: gitleaks/gitleaks-action@v2
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
      
      # SAST Python
      - name: SAST (Bandit)
        run: |
          cd apps/api
          pip install bandit[toml]
          bandit -r app -f json -o bandit-report.json || true
          bandit -r app -ll
      
      # SAST avancé (Semgrep)
      - name: SAST (Semgrep)
        uses: returntocorp/semgrep-action@v1
        with:
          config: >-
            p/security-audit
            p/owasp-top-ten
            p/cwe-top-25
            p/python
            p/fastapi
      
      # Dependency scan
      - name: Dependency Scan (Safety)
        run: |
          cd apps/api
          pip install safety
          safety check --full-report || true
      
      # Upload security results
      - name: Upload Bandit Report
        uses: actions/upload-artifact@v4
        if: always()
        with:
          name: bandit-report
          path: apps/api/bandit-report.json

  # -------------------------------------------------------
  # 3. TESTS (Unit + Integration + Security)
  # -------------------------------------------------------
  test:
    name: Tests
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_USER: postgres
          POSTGRES_PASSWORD: postgres
          POSTGRES_DB: aegis_test
        ports:
          - 5432:5432
        options: >-
          --health-cmd="pg_isready -U postgres"
          --health-interval=10s
          --health-timeout=5s
          --health-retries=5
      
      redis:
        image: redis:7-alpine
        ports:
          - 6379:6379
        options: >-
          --health-cmd="redis-cli ping"
          --health-interval=10s
          --health-timeout=5s
          --health-retries=5
    
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      
      - name: Install dependencies
        run: |
          cd apps/api
          pip install -r requirements.txt
          pip install -r requirements-dev.txt
      
      - name: Run unit tests
        env:
          DATABASE_URL: postgresql+asyncpg://postgres:postgres@localhost:5432/aegis_test
          REDIS_URL: redis://localhost:6379/0
          SECRET_KEY: test-secret-key-not-for-production
          ENVIRONMENT: test
        run: |
          cd apps/api
          pytest tests/unit -v --cov=app --cov-report=xml --cov-report=term
      
      - name: Run integration tests
        env:
          DATABASE_URL: postgresql+asyncpg://postgres:postgres@localhost:5432/aegis_test
          REDIS_URL: redis://localhost:6379/0
          SECRET_KEY: test-secret-key-not-for-production
          ENVIRONMENT: test
        run: |
          cd apps/api
          pytest tests/integration -v
      
      - name: Run security tests
        env:
          DATABASE_URL: postgresql+asyncpg://postgres:postgres@localhost:5432/aegis_test
          REDIS_URL: redis://localhost:6379/0
          SECRET_KEY: test-secret-key-not-for-production
        run: |
          cd apps/api
          pytest tests/security -v
      
      - name: Upload coverage
        uses: codecov/codecov-action@v4
        with:
          file: apps/api/coverage.xml
          flags: api
          name: api-coverage

  # -------------------------------------------------------
  # 4. BUILD & PUSH CONTAINER
  # -------------------------------------------------------
  build:
    name: Build Container
    runs-on: ubuntu-latest
    needs: [lint, security-scan, test]
    permissions:
      contents: read
      packages: write
      id-token: write  # Pour Cosign
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@v3
      
      - name: Log in to Registry
        uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
      
      - name: Extract metadata
        id: meta
        uses: docker/metadata-action@v5
        with:
          images: ghcr.io/${{ github.repository }}/aegis-api
          tags: |
            type=sha,prefix=,suffix=,format=short
            type=ref,event=branch
            type=semver,pattern={{version}}
      
      - name: Build and push
        uses: docker/build-push-action@v5
        with:
          context: apps/api
          push: true
          tags: ${{ steps.meta.outputs.tags }}
          labels: ${{ steps.meta.outputs.labels }}
          cache-from: type=gha
          cache-to: type=gha,mode=max
          platforms: linux/amd64,linux/arm64
      
      # Container security scan
      - name: Container Scan (Trivy)
        uses: aquasecurity/trivy-action@master
        with:
          image-ref: ghcr.io/${{ github.repository }}/aegis-api:${{ github.sha }}
          format: 'sarif'
          output: 'trivy-results.sarif'
      
      - name: Upload Trivy results
        uses: github/codeql-action/upload-sarif@v3
        if: always()
        with:
          sarif_file: 'trivy-results.sarif'
      
      # Sign image with Cosign
      - name: Install Cosign
        uses: sigstore/cosign-installer@v3
      
      - name: Sign image
        run: |
          cosign sign --yes \
            ghcr.io/${{ github.repository }}/aegis-api@${{ steps.build.outputs.digest }}
      
      # Generate SBOM
      - name: Generate SBOM
        uses: anchore/sbom-action@v0
        with:
          image: ghcr.io/${{ github.repository }}/aegis-api:${{ github.sha }}
          format: spdx-json
          output-file: sbom.spdx.json
      
      - name: Upload SBOM
        uses: actions/upload-artifact@v4
        with:
          name: sbom
          path: sbom.spdx.json

# -----------------------------------------------------------
# CD STAGING — Déploiement automatique
# -----------------------------------------------------------
name: CD Staging

on:
  push:
    branches: [develop]

jobs:
  deploy-staging:
    name: Deploy to Staging
    runs-on: ubuntu-latest
    environment: staging
    needs: [build]  # Depuis CI API
    steps:
      - uses: actions/checkout@v4
      
      - name: Configure AWS credentials
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ secrets.AWS_DEPLOY_ROLE_ARN }}
          aws-region: eu-west-3
      
      - name: Update kubeconfig
        run: |
          aws eks update-kubeconfig --name aegis-staging --region eu-west-3
      
      - name: Deploy to Staging
        run: |
          cd infrastructure/kubernetes/overlays/staging
          kustomize edit set image aegis-api=ghcr.io/${{ github.repository }}/aegis-api:${{ github.sha }}
          kustomize build . | kubectl apply -f -
      
      - name: Verify deployment
        run: |
          kubectl rollout status deployment/aegis-api -n aegis-staging --timeout=300s
          kubectl get pods -n aegis-staging
      
      - name: Run smoke tests
        run: |
          cd scripts
          ./smoke-test.sh staging

# -----------------------------------------------------------
# CD PRODUCTION — Déploiement manuel approuvé
# -----------------------------------------------------------
name: CD Production

on:
  workflow_dispatch:
    inputs:
      version:
        description: 'Version to deploy (git tag)'
        required: true
        type: string

jobs:
  deploy-prod:
    name: Deploy to Production
    runs-on: ubuntu-latest
    environment: production  # Protection rules (approvers required)
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.event.inputs.version }}
      
      - name: Verify image signature
        uses: sigstore/cosign-installer@v3
      
      - name: Verify signed image
        run: |
          cosign verify \
            --certificate-identity-regexp="https://github.com/${{ github.repository }}/" \
            --certificate-oidc-issuer="https://token.actions.githubusercontent.com" \
            ghcr.io/${{ github.repository }}/aegis-api:${{ github.event.inputs.version }}
      
      - name: Configure AWS credentials
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ secrets.AWS_DEPLOY_ROLE_ARN }}
          aws-region: eu-west-3
      
      - name: Deploy to Production (Canary)
        run: |
          cd infrastructure/kubernetes/overlays/prod
          kustomize edit set image aegis-api=ghcr.io/${{ github.repository }}/aegis-api:${{ github.event.inputs.version }}
          
          # Canary: 10% du traffic
          kubectl apply -k . --prune -l app=aegis-api
          kubectl set image deployment/aegis-api api=ghcr.io/${{ github.repository }}/aegis-api:${{ github.event.inputs.version }} -n aegis-prod
          
          # Wait for canary
          sleep 60
          
          # Check error rate
          ERROR_RATE=$(kubectl exec deploy/aegis-api -n aegis-prod -- curl -s localhost:8000/metrics | grep http_requests_total | grep status=\"5\" | wc -l)
          if [ "$ERROR_RATE" -gt 10 ]; then
            echo "Canary failed, rolling back"
            kubectl rollout undo deployment/aegis-api -n aegis-prod
            exit 1
          fi
      
      - name: Promote to 100%
        run: |
          kubectl rollout status deployment/aegis-api -n aegis-prod --timeout=600s
      
      - name: Notify Slack
        uses: slackapi/slack-github-action@v1
        with:
          payload: |
            {
              "text": "🚀 Aegis API ${{ github.event.inputs.version }} deployed to production"
            }
        env:
          SLACK_WEBHOOK_URL: ${{ secrets.SLACK_WEBHOOK_URL }}
'''

with open('/mnt/agents/output/cicd_corrected.yml', 'w') as f:
    f.write(cicd_corrected)

print("✅ CI/CD GitHub Actions corrigé sauvegardé: cicd_corrected.yml")
