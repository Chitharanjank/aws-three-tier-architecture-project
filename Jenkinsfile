pipeline {
  agent any

  environment {
      DOCKERHUB_CREDS = credentials('Dockerhubcredential')
      DOCKERHUB_REPO = "3-tier-app"
  }
  
  stages {
    stage("Build") {
      steps {
        sh '''
          docker build -t ${env.DOCKERHUB_CREDS_USR}/${env.DOCKERHUB_REPO}:$GIT_COMMIT .
        '''
      }
    }

    stage("Docker login") {
      steps {
        sh '''
           echo \$DOCKERHUB_CREDS_PSW | docker login -u \$DOCKERHUB_CREDS_USR --password-stdin 
        '''
      }
    }
  }
}
