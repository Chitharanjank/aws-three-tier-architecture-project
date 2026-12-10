pipeline {
  agent any

  stages {
    stage("Build") {
      steps {
        sh '''
          docker build -t app-image:$GIT-COMMIT
        '''
      }
    }
  }
}
