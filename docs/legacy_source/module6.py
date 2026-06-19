
# MODULE 7: Terraform - Infrastructure cloud (EKS, RDS, ElastiCache, S3)

terraform_code = '''
# ============================================================
# TERRAFORM - AEGIS AGENTS INFRASTRUCTURE
# AWS Provider, multi-AZ, encryption everywhere
# ============================================================

terraform {
  required_version = ">= 1.5.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.23"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.11"
    }
  }
  
  backend "s3" {
    bucket         = "aegis-terraform-state"
    key            = "prod/terraform.tfstate"
    region         = "eu-west-3"
    encrypt        = true
    dynamodb_table = "aegis-terraform-locks"
  }
}

provider "aws" {
  region = var.aws_region
  
  default_tags {
    tags = {
      Project     = "aegis-agents"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

# ============================================================
# VARIABLES
# ============================================================

variable "aws_region" {
  description = "AWS region"
  type        = string
  default     = "eu-west-3"  # Paris - RGPD compliant
}

variable "environment" {
  description = "Environment name"
  type        = string
  default     = "production"
}

variable "cluster_name" {
  description = "EKS cluster name"
  type        = string
  default     = "aegis-prod"
}

variable "vpc_cidr" {
  description = "VPC CIDR block"
  type        = string
  default     = "10.0.0.0/16"
}

# ============================================================
# VPC & NETWORKING
# ============================================================

module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 5.0"
  
  name = "aegis-${var.environment}"
  cidr = var.vpc_cidr
  
  azs             = ["${var.aws_region}a", "${var.aws_region}b", "${var.aws_region}c"]
  private_subnets = ["10.0.1.0/24", "10.0.2.0/24", "10.0.3.0/24"]
  public_subnets  = ["10.0.101.0/24", "10.0.102.0/24", "10.0.103.0/24"]
  
  enable_nat_gateway     = true
  single_nat_gateway     = false  # Multi-AZ pour HA
  enable_dns_hostnames   = true
  enable_dns_support     = true
  enable_flow_log        = true
  
  # Network ACLs restrictifs
  private_subnet_tags = {
    "kubernetes.io/role/internal-elb" = "1"
    "kubernetes.io/cluster/${var.cluster_name}" = "owned"
  }
  
  public_subnet_tags = {
    "kubernetes.io/role/elb" = "1"
    "kubernetes.io/cluster/${var.cluster_name}" = "owned"
  }
  
  tags = {
    Name = "aegis-vpc-${var.environment}"
  }
}

# ============================================================
# EKS CLUSTER
# ============================================================

module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 19.0"
  
  cluster_name    = var.cluster_name
  cluster_version = "1.29"
  
  vpc_id     = module.vpc.vpc_id
  subnet_ids = module.vpc.private_subnets
  
  # Encryption
  cluster_encryption_config = {
    provider_key_arn = aws_kms_key.eks.arn
    resources        = ["secrets"]
  }
  
  # Endpoint privé uniquement (pas d'accès public)
  cluster_endpoint_public_access  = false
  cluster_endpoint_private_access = true
  
  # Node groups séparés
  eks_managed_node_groups = {
    api = {
      name           = "api-pool"
      instance_types = ["m6i.2xlarge"]
      
      min_size     = 6
      max_size     = 50
      desired_size = 6
      
      capacity_type = "ON_DEMAND"
      
      labels = {
        workload = "api"
      }
      
      taints = [{
        key    = "dedicated"
        value  = "api"
        effect = "NO_SCHEDULE"
      }]
      
      update_config = {
        max_unavailable_percentage = 25
      }
    }
    
    workers = {
      name           = "worker-pool"
      instance_types = ["m6i.xlarge"]
      
      min_size     = 3
      max_size     = 100
      desired_size = 3
      
      capacity_type = "SPOT"  # Cost optimization pour workers
      
      labels = {
        workload = "workers"
      }
      
      taints = [{
        key    = "dedicated"
        value  = "workers"
        effect = "NO_SCHEDULE"
      }]
    }
    
    sandbox = {
      name           = "sandbox-pool"
      instance_types = ["m6i.large"]
      
      min_size     = 2
      max_size     = 20
      desired_size = 2
      
      capacity_type = "ON_DEMAND"
      
      labels = {
        workload = "sandbox"
      }
      
      taints = [{
        key    = "dedicated"
        value  = "sandbox"
        effect = "NO_SCHEDULE"
      }]
    }
  }
  
  # IRSA (IAM Roles for Service Accounts)
  enable_irsa = true
  
  # Cluster addons
  cluster_addons = {
    coredns = {
      most_recent = true
    }
    kube-proxy = {
      most_recent = true
    }
    vpc-cni = {
      most_recent = true
    }
    aws-ebs-csi-driver = {
      most_recent = true
    }
  }
  
  tags = {
    Name = "aegis-eks-${var.environment}"
  }
}

# ============================================================
# RDS POSTGRESQL (AURORA SERVERLESS V2)
# ============================================================

resource "aws_rds_cluster" "aegis" {
  cluster_identifier     = "aegis-${var.environment}"
  engine                 = "aurora-postgresql"
  engine_version         = "15.4"
  engine_mode            = "provisioned"
  
  database_name   = "aegis"
  master_username = "aegis_admin"
  master_password = random_password.db_master.result
  
  # Serverless v2 scaling
  serverlessv2_scaling_configuration {
    min_capacity = 2   # 2 ACU
    max_capacity = 64  # 64 ACU
  }
  
  # Multi-AZ
  availability_zones = ["${var.aws_region}a", "${var.aws_region}b", "${var.aws_region}c"]
  
  # Encryption
  storage_encrypted = true
  kms_key_id        = aws_kms_key.rds.arn
  
  # Backup
  backup_retention_period = 35
  preferred_backup_window = "03:00-04:00"
  
  # Deletion protection
  deletion_protection = true
  skip_final_snapshot = false
  final_snapshot_identifier = "aegis-${var.environment}-final"
  
  # VPC
  db_subnet_group_name   = aws_db_subnet_group.aegis.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  
  # Logging
  enabled_cloudwatch_logs_exports = ["postgresql"]
  
  tags = {
    Name = "aegis-rds-${var.environment}"
  }
}

resource "aws_rds_cluster_instance" "aegis_writer" {
  identifier           = "aegis-${var.environment}-writer"
  cluster_identifier   = aws_rds_cluster.aegis.id
  instance_class       = "db.serverless"
  engine               = aws_rds_cluster.aegis.engine
  
  performance_insights_enabled    = true
  performance_insights_kms_key_id = aws_kms_key.rds.arn
  
  monitoring_interval = 60
  monitoring_role_arn = aws_iam_role.rds_monitoring.arn
}

resource "aws_rds_cluster_instance" "aegis_reader" {
  count              = 2  # 2 read replicas
  identifier         = "aegis-${var.environment}-reader-${count.index + 1}"
  cluster_identifier = aws_rds_cluster.aegis.id
  instance_class     = "db.serverless"
  engine             = aws_rds_cluster.aegis.engine
  
  performance_insights_enabled = true
}

# ============================================================
# ELASTICACHE REDIS (CLUSTER MODE)
# ============================================================

resource "aws_elasticache_replication_group" "aegis" {
  replication_group_id = "aegis-${var.environment}"
  description          = "Aegis Redis cluster"
  
  node_type            = "cache.r6g.xlarge"
  num_cache_clusters   = 3  # 1 par AZ
  
  automatic_failover_enabled = true
  multi_az_enabled           = true
  
  engine               = "redis"
  engine_version       = "7.0"
  port                 = 6379
  
  # Encryption
  at_rest_encryption_enabled  = true
  kms_key_id                  = aws_kms_key.elasticache.arn
  transit_encryption_enabled  = true
  auth_token                  = random_password.redis_auth.result
  
  # Security
  security_group_ids = [aws_security_group.elasticache.id]
  subnet_group_name  = aws_elasticache_subnet_group.aegis.name
  
  # Maintenance
  maintenance_window = "mon:04:00-mon:05:00"
  
  snapshot_retention_limit = 7
  snapshot_window          = "05:00-06:00"
  
  tags = {
    Name = "aegis-redis-${var.environment}"
  }
}

# ============================================================
# S3 BUCKETS (Logs, Artefacts, Backups)
# ============================================================

resource "aws_s3_bucket" "logs" {
  bucket = "aegis-logs-${var.environment}-${data.aws_caller_identity.current.account_id}"
  
  tags = {
    Name = "aegis-logs-${var.environment}"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "logs" {
  bucket = aws_s3_bucket.logs.id
  
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.s3.arn
      sse_algorithm     = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_versioning" "logs" {
  bucket = aws_s3_bucket.logs.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "logs" {
  bucket = aws_s3_bucket.logs.id
  
  rule {
    id     = "archive-old-logs"
    status = "Enabled"
    
    transition {
      days          = 90
      storage_class = "GLACIER"
    }
    
    expiration {
      days = 2555  # 7 ans (conformité)
    }
  }
}

resource "aws_s3_bucket_public_access_block" "logs" {
  bucket = aws_s3_bucket.logs.id
  
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Bucket artefacts (prompts versionnés, exports)
resource "aws_s3_bucket" "artefacts" {
  bucket = "aegis-artefacts-${var.environment}-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artefacts" {
  bucket = aws_s3_bucket.artefacts.id
  
  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.s3.arn
      sse_algorithm     = "aws:kms"
    }
  }
}

# ============================================================
# KMS KEYS
# ============================================================

resource "aws_kms_key" "eks" {
  description             = "EKS cluster encryption"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "Enable IAM User Permissions"
        Effect = "Allow"
        Principal = {
          AWS = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"
        }
        Action   = "kms:*"
        Resource = "*"
      },
      {
        Sid    = "Allow EKS Service"
        Effect = "Allow"
        Principal = {
          Service = "eks.amazonaws.com"
        }
        Action = [
          "kms:Encrypt",
          "kms:Decrypt",
          "kms:GenerateDataKey*"
        ]
        Resource = "*"
      }
    ]
  })
}

resource "aws_kms_key" "rds" {
  description             = "RDS encryption"
  deletion_window_in_days = 30
  enable_key_rotation     = true
}

resource "aws_kms_key" "elasticache" {
  description             = "ElastiCache encryption"
  deletion_window_in_days = 30
  enable_key_rotation     = true
}

resource "aws_kms_key" "s3" {
  description             = "S3 encryption"
  deletion_window_in_days = 30
  enable_key_rotation     = true
}

# ============================================================
# SECURITY GROUPS
# ============================================================

resource "aws_security_group" "rds" {
  name_prefix = "aegis-rds-"
  vpc_id      = module.vpc.vpc_id
  
  ingress {
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = module.vpc.private_subnets_cidr_blocks
    description = "PostgreSQL from private subnets"
  }
  
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
  
  tags = {
    Name = "aegis-rds-sg"
  }
}

resource "aws_security_group" "elasticache" {
  name_prefix = "aegis-elasticache-"
  vpc_id      = module.vpc.vpc_id
  
  ingress {
    from_port   = 6379
    to_port     = 6379
    protocol    = "tcp"
    cidr_blocks = module.vpc.private_subnets_cidr_blocks
  }
  
  tags = {
    Name = "aegis-elasticache-sg"
  }
}

# ============================================================
# RANDOM PASSWORDS
# ============================================================

resource "random_password" "db_master" {
  length  = 32
  special = false
}

resource "random_password" "redis_auth" {
  length  = 32
  special = false
}

# ============================================================
# DATA SOURCES
# ============================================================

data "aws_caller_identity" "current" {}

# ============================================================
# OUTPUTS
# ============================================================

output "cluster_endpoint" {
  description = "EKS cluster endpoint"
  value       = module.eks.cluster_endpoint
  sensitive   = true
}

output "rds_endpoint" {
  description = "RDS cluster endpoint"
  value       = aws_rds_cluster.aegis.endpoint
  sensitive   = true
}

output "redis_endpoint" {
  description = "Redis primary endpoint"
  value       = aws_elasticache_replication_group.aegis.primary_endpoint_address
  sensitive   = true
}
'''

with open('/mnt/agents/output/terraform_main.tf', 'w') as f:
    f.write(terraform_code)

print("✅ Terraform infrastructure sauvegardé: terraform_main.tf")
