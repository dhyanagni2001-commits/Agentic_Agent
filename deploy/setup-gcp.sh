#!/bin/sh
set -eu
: "${PROJECT_ID:?Set PROJECT_ID}" "${REGION:=us-west1}" "${AR_REPO:=a3}" "${BUCKET:=${PROJECT_ID}-a3-state}" "${SA:=a3-agent}"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com secretmanager.googleapis.com storage.googleapis.com logging.googleapis.com --project="$PROJECT_ID"
gcloud artifacts repositories describe "$AR_REPO" --location="$REGION" --project="$PROJECT_ID" >/dev/null 2>&1 || gcloud artifacts repositories create "$AR_REPO" --repository-format=docker --location="$REGION" --project="$PROJECT_ID"
gcloud storage buckets describe "gs://$BUCKET" --project="$PROJECT_ID" >/dev/null 2>&1 || gcloud storage buckets create "gs://$BUCKET" --location="$REGION" --project="$PROJECT_ID"
gcloud iam service-accounts describe "$SA@$PROJECT_ID.iam.gserviceaccount.com" --project="$PROJECT_ID" >/dev/null 2>&1 || gcloud iam service-accounts create "$SA" --project="$PROJECT_ID"
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$SA@$PROJECT_ID.iam.gserviceaccount.com" --role=roles/storage.objectAdmin --project="$PROJECT_ID"
