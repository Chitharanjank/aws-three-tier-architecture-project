# Photo Vault — Dockerized login + image upload app on AWS

![Architecture](aws-docker-app-architecture.drawio.png)

Flask app that runs in a Docker container on EC2 (private subnet, behind an ALB).

- Users register and sign in; credentials (password hashes) are stored in **Amazon RDS (MySQL)**.
- Signed-in users upload pictures, which are stored in a **private S3 bucket**.
- The app talks to S3 through the **EC2 instance's IAM role**. No access key or secret key is needed.
- An optional **S3 event → Lambda → SNS** pipeline emails you the image details on every upload.

**Tech stack:** AWS (VPC, EC2, ALB, Auto Scaling, RDS, S3, Lambda, SNS, Route 53, IAM) · Terraform · Jenkins · Docker · Python (Flask)

## Request flow

```
User → Route 53 → Internet Gateway → ALB (public subnets)
     → Target group → EC2 + Docker container (private subnets, ASG)
          ├── login / users / image records → RDS MySQL (DB subnets)
          └── image upload → S3 (via IAM role)
                                └── ObjectCreated → Lambda → SNS → email
```

## Repository structure

```
aws-three-tier-architecture-project/
├── iac-terraform/
│   ├── main.tf               # AWS infrastructure
│   ├── provider.tf           # AWS provider configuration
│   └── variables.tf          # Input variables
├── lambda/
│   └── notify.py             # S3 event → SNS email
├── src/
│   ├── app.py                # Flask app (auth, RDS, S3)
│   └── templates/            # HTML templates
├── architecture.png          # Architecture diagram
├── Dockerfile
├── Jenkinsfile               # CI/CD pipeline
├── requirements.txt
└── README.md
```

## Provision infrastructure with Terraform

The `iac-terraform/` folder contains the Terraform code for the AWS infrastructure. Review `variables.tf` and set your values before applying.

```bash
cd iac-terraform
terraform init
terraform plan
terraform apply
```

To remove everything and avoid AWS charges:

```bash
terraform destroy
```

## CI/CD with Jenkins

The `Jenkinsfile` builds the Docker image and pushes it to the registry, tagged with the Git commit SHA (for example `chitharanjank/3-tier-app:<commit-sha>`). Create a Jenkins Pipeline job pointing to this repository and add your registry credentials in Jenkins.

## Configuration (environment variables)

| Variable | Required | Default | Description |
|---|---|---|---|
| `DB_HOST` | yes | – | RDS endpoint, e.g. `mydb.abc123.ap-south-1.rds.amazonaws.com` |
| `DB_USER` | yes | – | RDS username |
| `DB_PASSWORD` | yes | – | RDS password |
| `DB_NAME` | no | `appdb` | Database name (created automatically if missing) |
| `DB_PORT` | no | `3306` | RDS port |
| `S3_BUCKET` | yes | – | Bucket name for uploads |
| `AWS_REGION` | no | `ap-south-1` | Region of the S3 bucket |
| `SECRET_KEY` | recommended | derived | Flask session key. Use the **same value on every instance**. |
| `MAX_UPLOAD_MB` | no | `5` | Max upload size |
| `COOKIE_SECURE` | no | `false` | Set `true` when the site is served over HTTPS |
| `PORT` | no | `5000` | Port inside the container |

Tables (`users`, `images`) are created automatically on startup.

## Build

```bash
docker build -t chitharanjank/3-tier-app:69b6f31c7b1d2997281ea1f06ee14ef836546e64 .
```

## Run (port mapping + RDS + S3, no AWS keys)

Host port **80** maps to container port **5000**:

```bash
docker run -d --name photo-app --restart unless-stopped \
  -p 80:5000 \
  -e DB_HOST=mydb.abc123.ap-south-1.rds.amazonaws.com \
  -e DB_USER=admin \
  -e DB_PASSWORD='YourDbPassword' \
  -e DB_NAME=appdb \
  -e S3_BUCKET=my-photo-vault-bucket \
  -e AWS_REGION=ap-south-1 \
  -e SECRET_KEY='replace-with-a-long-random-string' \
  chitharanjank/3-tier-app:69b6f31c7b1d2997281ea1f06ee14ef836546e64
```

Generate a secret key with `openssl rand -hex 32`.

Check it:

```bash
docker logs -f photo-app        # should print "Database ready"
curl http://localhost/health    # ok
```

To use a different host port, change the left side, e.g. `-p 8080:5000`.

## AWS prerequisites

### 1. IAM role for the EC2 instances (instance profile)

Attach this policy to the role used by your launch template (replace the bucket name):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject"],
      "Resource": "arn:aws:s3:::my-photo-vault-bucket/uploads/*"
    }
  ]
}
```

### 2. IMDS hop limit = 2 (important for containers)

Containers reach the instance credentials through the metadata service. With IMDSv2 the default hop limit
of 1 blocks containers, and you will see `Unable to locate credentials`. Set the hop limit to 2:

- Launch template → *Advanced details* → **Metadata response hop limit = 2**, or
- On a running instance:

```bash
aws ec2 modify-instance-metadata-options \
  --instance-id i-0123456789abcdef0 \
  --http-tokens required --http-put-response-hop-limit 2
```

### 3. Security groups

| SG | Inbound rule |
|---|---|
| ALB SG | 80/443 from `0.0.0.0/0` |
| App (EC2) SG | TCP 80 from the ALB SG |
| RDS SG | TCP 3306 from the App SG |

### 4. S3 bucket

- Keep **Block all public access = ON**. The app shows images with 15-minute pre-signed URLs.
- Same region as the app (`AWS_REGION`).

### 5. Target group / ALB health check

- Protocol HTTP, port 80 (the host port you mapped), path `/health`, success code `200`.

### 6. RDS

- Engine: MySQL 8.x, in the private DB subnets, Multi-AZ optional.
- You can set an *Initial database name*, or let the app create `DB_NAME` itself.

## EC2 user data (for the Auto Scaling launch template)

```bash
#!/bin/bash
dnf install -y docker
systemctl enable --now docker

# Pull from your registry (ECR example). The instance role also needs ECR read permissions.
aws ecr get-login-password --region ap-south-1 | \
  docker login --username AWS --password-stdin <account-id>.dkr.ecr.ap-south-1.amazonaws.com

docker run -d --name photo-app --restart unless-stopped -p 80:5000 \
  -e DB_HOST=<rds-endpoint> -e DB_USER=<user> -e DB_PASSWORD='<password>' \
  -e S3_BUCKET=<bucket> -e AWS_REGION=ap-south-1 -e SECRET_KEY='<same-on-all-instances>' \
  <account-id>.dkr.ecr.ap-south-1.amazonaws.com/photo-app:1.0
```

Better: store the DB password in Secrets Manager or SSM Parameter Store and fetch it in user data.

## Email notification on upload (S3 → Lambda → SNS)

1. **SNS**: create a topic, add an *Email* subscription, and confirm it from your inbox.
2. **Lambda**: create a Python 3.12 function from `lambda/notify.py`.
   - Environment variable: `SNS_TOPIC_ARN=<your topic ARN>`
   - Execution role permissions: `sns:Publish` on the topic, `s3:GetObject` on `my-photo-vault-bucket/uploads/*`, plus basic CloudWatch Logs.
3. **S3 trigger**: bucket → *Properties* → *Event notifications* → create.
   - Event type: `All object create events`, prefix `uploads/`, destination: the Lambda function.
4. Upload an image in the app and you should get an email with the bucket, key, uploader, size and time.

## CloudWatch / Config suggestions

- Alarms: ALB `HTTPCode_Target_5XX_Count`, target group `UnHealthyHostCount`, ASG/EC2 `CPUUtilization`, RDS `CPUUtilization`, `FreeStorageSpace` and `DatabaseConnections`, Lambda `Errors`. Send alarms to an SNS topic.
- AWS Config rules: `s3-bucket-public-read-prohibited`, `rds-storage-encrypted`, `restricted-ssh`, `rds-instance-public-access-check`.

## Local testing

RDS lives in a private subnet, so test on an EC2 instance in the VPC (or via a bastion/SSM). For a quick local
run on your laptop against a local MySQL, you can pass temporary credentials **for development only**:

```bash
docker run --rm -p 5000:5000 \
  -e DB_HOST=host.docker.internal -e DB_USER=root -e DB_PASSWORD=root \
  -e S3_BUCKET=my-dev-bucket -e AWS_REGION=ap-south-1 \
  -v ~/.aws:/home/appuser/.aws:ro -e HOME=/home/appuser \
  chitharanjank/3-tier-app:69b6f31c7b1d2997281ea1f06ee14ef836546e64
```

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Container exits: `Missing required environment variable` | Pass `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `S3_BUCKET` |
| Logs repeat `DB not ready` | RDS SG must allow 3306 from the app SG; check endpoint, user and password |
| `Unable to locate credentials` | No instance profile attached, or IMDS hop limit is 1 (set it to 2) |
| `AccessDenied` on upload | IAM role lacks `s3:PutObject` on `uploads/*`, or the bucket name is wrong |
| Images show a broken link after a while | Pre-signed URL expired (15 min) or role credentials rotated; reload the page |
| Logged out randomly behind the ALB | `SECRET_KEY` differs between instances; use the same value everywhere |
| ALB shows targets unhealthy | Health check path must be `/health`, port must match the host port in `-p` |
| Upload rejected | Only png/jpg/gif/webp up to `MAX_UPLOAD_MB` |

## Security notes

- Passwords are hashed (PBKDF2 via Werkzeug); forms use CSRF tokens; the container runs as a non-root user.
- Terminate HTTPS at the ALB (ACM certificate) and set `COOKIE_SECURE=true`.
- Do not bake secrets into the image; pass them at runtime or fetch them from Secrets Manager.
