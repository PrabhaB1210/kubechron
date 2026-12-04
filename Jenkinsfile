// KubeChron CI/CD pipeline.
// Jenkins asks Kubernetes for a temporary AGENT POD with three containers (python, kaniko, kubectl),
// runs every stage inside it, and Kubernetes deletes the pod afterwards.
//
//   Git push -> Checkout -> Test -> Build & push images to Docker Hub (Kaniko) -> Deploy (kubectl rollout)
//
// Needs a Jenkins credential with id 'dockerhub' (username + access token) - created automatically by jenkins/casc.yaml.
pipeline {
  agent {
    kubernetes {
      yaml '''
apiVersion: v1
kind: Pod
metadata:
  labels:
    app.kubernetes.io/part-of: kubechron
    app.kubernetes.io/component: ci-agent
spec:
  serviceAccountName: jenkins
  containers:
    - name: python
      image: python:3.12-slim
      command: [sleep]
      args: [infinity]
      env:                                   # lets scripts/github-status.py put the tick on GitHub
        - name: GITHUB_TOKEN
          valueFrom: { secretKeyRef: { name: jenkins-secrets, key: GITHUB_TOKEN, optional: true } }
      resources:
        requests: { cpu: 100m, memory: 256Mi }
        limits:   { cpu: "1",  memory: 768Mi }
    - name: kaniko
      image: gcr.io/kaniko-project/executor:v1.24.0-debug
      command: [/busybox/cat]
      tty: true
      resources:
        requests: { cpu: 250m, memory: 512Mi }
        limits:   { cpu: "1",  memory: 1536Mi }
    - name: kubectl
      image: alpine/k8s:1.30.2
      command: [sleep]
      args: [infinity]
      resources:
        requests: { cpu: 50m,  memory: 64Mi }
        limits:   { cpu: 500m, memory: 256Mi }
'''
    }
  }

  options { timeout(time: 30, unit: 'MINUTES'); disableConcurrentBuilds() }

  environment {
    DH = credentials('dockerhub')            // gives DH_USR and DH_PSW (masked in the log)
    NAMESPACE = 'kubechron'
  }

  stages {
    stage('Checkout') {
      steps {
        checkout scm
        script {
          env.GIT_SHORT = sh(script: 'git rev-parse --short=7 HEAD', returnStdout: true).trim()
          env.GIT_FULL  = sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
          env.REPO_URL  = sh(script: 'git config --get remote.origin.url', returnStdout: true).trim()
          env.IMAGE_TAG = "${env.BUILD_NUMBER}-${env.GIT_SHORT}"
          currentBuild.displayName = "#${env.BUILD_NUMBER} ${env.GIT_SHORT}"
        }
        container('python') {
          sh 'python scripts/github-status.py pending "Build #$BUILD_NUMBER is running" || true'
        }
      }
    }

    stage('Test') {
      steps {
        container('python') {
          sh '''
            pip install -q -r backend/requirements.txt -r worker/requirements.txt pytest
            python -m compileall -q backend worker
            python -m pytest -q tests
          '''
        }
      }
    }

    stage('Build & push images') {
      steps {
        container('kaniko') {
          sh '''
            mkdir -p /kaniko/.docker
            AUTH=$(printf '%s:%s' "$DH_USR" "$DH_PSW" | base64 | tr -d '\\n')
            printf '{"auths":{"https://index.docker.io/v1/":{"auth":"%s"}}}' "$AUTH" > /kaniko/.docker/config.json
            for c in backend frontend worker; do
              /kaniko/executor --context="dir://$WORKSPACE/$c" --dockerfile="$WORKSPACE/$c/Dockerfile" \
                --destination="$DH_USR/kubechron-$c:$IMAGE_TAG" --destination="$DH_USR/kubechron-$c:latest" --cleanup
            done
          '''
        }
      }
    }

    stage('Deploy') {
      when { expression { return env.GIT_BRANCH == null || env.GIT_BRANCH.endsWith('main') } }
      steps {
        container('kubectl') {
          sh '''
            set -e
            WORKER="$DH_USR/kubechron-worker:$IMAGE_TAG"
            kubectl -n $NAMESPACE set image deployment/kubechron-backend  api=$DH_USR/kubechron-backend:$IMAGE_TAG
            kubectl -n $NAMESPACE set image deployment/kubechron-frontend web=$DH_USR/kubechron-frontend:$IMAGE_TAG
            kubectl -n $NAMESPACE set env deployment/kubechron-backend WORKER_IMAGE=$WORKER IMAGE_PULL_POLICY=IfNotPresent
            for cj in $(kubectl -n $NAMESPACE get cronjob -o name); do
              kubectl -n $NAMESPACE patch $cj --type=json -p "[
                {\\"op\\":\\"replace\\",\\"path\\":\\"/spec/jobTemplate/spec/template/spec/containers/0/image\\",\\"value\\":\\"$WORKER\\"},
                {\\"op\\":\\"replace\\",\\"path\\":\\"/spec/jobTemplate/spec/template/spec/initContainers/0/image\\",\\"value\\":\\"$WORKER\\"}]"
            done
            kubectl -n $NAMESPACE rollout status deployment/kubechron-backend  --timeout=240s
            kubectl -n $NAMESPACE rollout status deployment/kubechron-frontend --timeout=240s
          '''
        }
      }
    }
  }

  post {
    success {
      container('python') {
        sh 'python scripts/github-status.py success "Tests passed, images pushed and deployed" || true'
      }
      echo "Deployed ${env.IMAGE_TAG} - open the dashboard's CI/CD page to see it live."
    }
    unsuccessful {
      container('python') {
        sh 'python scripts/github-status.py failure "Pipeline failed - see the red stage in Jenkins" || true'
      }
      echo 'Pipeline failed - see the stage that turned red.'
    }
  }
}
