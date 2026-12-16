pipeline {
  agent any
  environment {
    AWS_REGION         = 'us-east-1'
    AWS_DEFAULT_REGION = 'us-east-1'
    REPO               = 'auditpilot'
    ACCOUNT_ID = sh(returnStdout: true, script: 'aws sts get-caller-identity --query Account --output text').trim()
    REGISTRY   = "${ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
    IMAGE      = "${REGISTRY}/${REPO}"
  }
  stages {
    stage('Build image') {
      steps { sh 'docker build -t $IMAGE:$BUILD_NUMBER -t $IMAGE:latest .' }
    }
    stage('Run tests') {
      steps { sh 'docker run --rm $IMAGE:$BUILD_NUMBER pytest -q' }
    }
    stage('Push to ECR') {
      steps {
        sh '''
          aws ecr get-login-password --region $AWS_REGION | \
            docker login --username AWS --password-stdin $REGISTRY
          docker push $IMAGE:$BUILD_NUMBER
          docker push $IMAGE:latest
        '''
      }
    }
    stage('Deploy') {
      steps {
        withCredentials([string(credentialsId: 'gemini_api_key', variable: 'GKEY')]) {
          sh '''
            docker rm -f auditpilot || true
            docker run -d --name auditpilot --restart unless-stopped -p 80:8080 \
              -e GOOGLE_API_KEY="$GKEY" -e GOOGLE_GENAI_USE_VERTEXAI=FALSE $IMAGE:$BUILD_NUMBER
            curl -fs --retry 10 --retry-connrefused --retry-delay 3 http://localhost/health
          '''
        }
      }
    }
  }
  post { always { sh 'docker image prune -f' } }
}
