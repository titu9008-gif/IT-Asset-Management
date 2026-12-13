Database file: it_asset_management.sql
Database name created by the script: itams_complete
Engine: MySQL 8.0.16+ (CHECK constraints are enforced from 8.0.16)
Contains: 7 application tables plus fictional demo data.
Safety: creates a separate database named itams_complete (CREATE DATABASE IF NOT EXISTS) and does not drop or modify any existing database.
Import once: the tables are created without IF NOT EXISTS, so the import fails if they already exist in itams_complete.
