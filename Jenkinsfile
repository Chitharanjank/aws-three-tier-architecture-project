pipeline {
  agent any

  stages {
    stage("Build") {
      steps {
        sh '''
          printenv
          docker build -t app-image:$GIT-COMMIT .
        '''
      }
    }
  }
}
