pipeline {
    agent any

    environment {
        PYTHON_VERSION = '3.12'
        PIP_CACHE_DIR = "${WORKSPACE}/.cache/pip"
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Backend Environment Setup') {
            steps {
                sh '''
                    python3.12 -m venv backend/.venv
                    . backend/.venv/bin/activate
                    pip install --upgrade pip
                    pip install -r backend/requirements.txt -r backend/requirements-dev.txt
                '''
            }
        }

        stage('Backend Linting & Formatting') {
            steps {
                sh '''
                    . backend/.venv/bin/activate
                    cd backend
                    ruff check .
                    ruff format --check .
                    mypy app
                '''
            }
        }

        stage('Backend Automated Tests') {
            steps {
                sh '''
                    . backend/.venv/bin/activate
                    cd backend
                    pytest --junitxml=junit-backend.xml
                '''
            }
            post {
                always {
                    junit testResults: 'backend/junit-backend.xml', allowEmptyResults: true
                }
            }
        }

        stage('Docker Image Build') {
            steps {
                sh '''
                    docker build -t recoverysim-backend:${BUILD_NUMBER} ./backend
                '''
            }
        }
    }

    post {
        success {
            echo "Pipeline succeeded for RecoverySim AI build #${BUILD_NUMBER}."
        }
        failure {
            echo "Pipeline failed for RecoverySim AI build #${BUILD_NUMBER}."
        }
        cleanup {
            cleanWs deleteDirs: true, notFailBuild: true
        }
    }
}
