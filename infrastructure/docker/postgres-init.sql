-- Runs once when the Postgres volume is first created.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE DATABASE newsmind_test OWNER newsmind;
\connect newsmind_test
CREATE EXTENSION IF NOT EXISTS vector;
