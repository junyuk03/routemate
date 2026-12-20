# RouteMate

위치 기반 실시간 공동배달·카풀 매칭 서비스 (AWS 서울/도쿄 하이브리드 아키텍처)

## 아키텍처 요약
- **서울 (`ap-northeast-2`)**: CloudFront(S3 OAC + ALB 멀티 오리진), ECS Fargate(ARM64, FastAPI), RDS PostgreSQL(PostGIS), ElastiCache Serverless(Valkey), DynamoDB(`routemate-chat-logs`, TTL 24h), Cognito User Pool
- **도쿄 (`ap-northeast-1`)**: Amazon Location Service(Tracker + Geofence 100m) -> EventBridge(`ENTER`) -> Lambda -> SNS 이메일 알림

## 주요 구성 및 파일
- `backend/app/main.py`: 반경 탐색(`postgis`/`valkey`), 정산 API, WebSocket 채팅, Cognito 토큰 검증
- `backend/requirements.txt`: FastAPI, Uvicorn, psycopg, redis(Cluster), boto3 등 의존성
- `frontend/`: React + Vite 단일 화면(상대 경로 `/api`, `/ws`)
- `infra/geofence_lambda/lambda_function.py`: 지오펜스 진입 알림 Lambda
- `scripts/test_geofence_aws.py`: 도쿄 트래커 모의 GPS 전송 스크립트
- `scripts/bench_geo.py`: 반경(500/1000/2000m)별 PostGIS vs Valkey 응답 시간 측정
- `scripts/load_test.py`: ECS Fargate 부하 테스트 스크립트

## 환경 변수 요약
- **백엔드 (ECS Fargate)**: `DATABASE_URL`, `REDIS_URL`, `REDIS_CLUSTER`, `INIT_DB_ON_STARTUP`, `CHAT_TABLE_NAME`, `COGNITO_REGION`, `AWS_REGION`
- **Lambda (도쿄)**: `SNS_TOPIC_ARN`
- **로컬 검증 기록 (Git 제외)**: `infra/phase-b.local.env`, `infra/phase-c.local.env`

## 실측 검증 요약
### PostGIS vs Valkey 반경 조회 비교
| 엔진 | 반경(m) | 건수 | srv_avg_ms | srv_p95_ms | http_avg_ms |
| :--- | :---: | :---: | :---: | :---: | :---: |
| postgis | 500 | 1 | 37.454 | 41.564 | 94.0 |
| valkey | 500 | 1 | 1.942 | 2.060 | 64.1 |
| postgis | 1000 | 2 | 37.041 | 38.220 | 84.4 |
| valkey | 1000 | 2 | 1.963 | 2.067 | 60.6 |
| postgis | 2000 | 3 | 39.395 | 46.344 | 80.3 |
| valkey | 2000 | 3 | 2.005 | 2.105 | 128.2 |

> 측정 범위 주석: `valkey`는 `GEOSEARCH` 호출 구간 중심, `postgis`는 SQL 실행 및 결과 수신 구간을 기준으로 측정되었습니다.

### 부하 테스트 및 지표
- **부하 테스트**: 270초간 `ok=9142`, `err=0` (오류율 0%, 평균 약 33.9 req/s)
- **ECS CPU 지표**: 부하 테스트 구간에서 CPU Maximum 약 97.69%, Average 약 24%대 기록

## 실행 및 배포 참고
- 로컬 개발: `docker compose up -d --build` 및 `frontend/` Vite 개발 서버 실행
- AWS 구축: CLI 기반 서울/도쿄 리전 구성(보고서·제출 후 과금 리소스 정리)
