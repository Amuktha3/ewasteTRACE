-- E-WasteTrace relational schema (MySQL 8.0.16+; CHECK constraints are enforced)
SET NAMES utf8mb4;
DROP DATABASE IF EXISTS ewastetrace;
CREATE DATABASE ewastetrace CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE ewastetrace;

CREATE TABLE `ORGANIZATION` (
  `organization_id` INT NOT NULL AUTO_INCREMENT,
  `org_name` VARCHAR(150) NOT NULL,
  `org_type` ENUM('COLLECTION_AGENCY','TRANSPORTER','RECYCLER','PRODUCER','AUDIT_FIRM') NOT NULL,
  `registration_number` VARCHAR(50) NOT NULL,
  `gstin` CHAR(15),
  `contact_email` VARCHAR(120) NOT NULL,
  `contact_phone` VARCHAR(20),
  `address_line` VARCHAR(255) NOT NULL,
  `city` VARCHAR(60) NOT NULL,
  `state` VARCHAR(60) NOT NULL,
  `pincode` CHAR(6) NOT NULL,
  `status` ENUM('ACTIVE','SUSPENDED','INACTIVE') NOT NULL,
  `registered_on` DATE NOT NULL,
  PRIMARY KEY (`organization_id`),
  UNIQUE KEY `uq_organization_registration_number` (`registration_number`),
  UNIQUE KEY `uq_organization_gstin` (`gstin`)
) ENGINE=InnoDB;

CREATE TABLE `USER` (
  `user_id` INT NOT NULL AUTO_INCREMENT,
  `organization_id` INT,
  `full_name` VARCHAR(120) NOT NULL,
  `email` VARCHAR(120) NOT NULL,
  `phone` VARCHAR(20),
  `role` ENUM('ADMIN','COLLECTION_AGENCY','TRANSPORTER','RECYCLER','AUDITOR') NOT NULL,
  `password_hash` VARCHAR(255) NOT NULL,
  `is_active` BOOLEAN NOT NULL,
  `created_at` DATETIME NOT NULL,
  `last_login_at` DATETIME,
  PRIMARY KEY (`user_id`),
  UNIQUE KEY `uq_user_email` (`email`),
  CONSTRAINT `fk_user_organization_id` FOREIGN KEY (`organization_id`) REFERENCES `ORGANIZATION` (`organization_id`)
) ENGINE=InnoDB;

CREATE TABLE `FACILITY` (
  `facility_id` INT NOT NULL AUTO_INCREMENT,
  `organization_id` INT NOT NULL,
  `facility_name` VARCHAR(150) NOT NULL,
  `facility_type` ENUM('COLLECTION_CENTRE','STORAGE','DISMANTLING','RECYCLING') NOT NULL,
  `authorized_material_category` ENUM('ITEW','CEEW','LSEEW','EETW','MDW','LIW','BATTERY') NOT NULL,
  `capacity_kg_per_month` DECIMAL(12,2) NOT NULL,
  `authorization_number` VARCHAR(50) NOT NULL,
  `authorization_valid_until` DATE NOT NULL,
  `address_line` VARCHAR(255) NOT NULL,
  `city` VARCHAR(60) NOT NULL,
  `state` VARCHAR(60) NOT NULL,
  `pincode` CHAR(6) NOT NULL,
  `latitude` DECIMAL(9,6),
  `longitude` DECIMAL(9,6),
  `status` ENUM('ACTIVE','SUSPENDED','DECOMMISSIONED') NOT NULL,
  `created_at` DATETIME NOT NULL,
  PRIMARY KEY (`facility_id`),
  UNIQUE KEY `uq_facility_authorization_number` (`authorization_number`),
  CONSTRAINT `fk_facility_organization_id` FOREIGN KEY (`organization_id`) REFERENCES `ORGANIZATION` (`organization_id`),
  CONSTRAINT `chk_facility_1` CHECK (capacity_kg_per_month > 0)
) ENGINE=InnoDB;

CREATE TABLE `BATCH` (
  `batch_id` VARCHAR(20) NOT NULL,
  `material_category` ENUM('ITEW','CEEW','LSEEW','EETW','MDW','LIW','BATTERY') NOT NULL,
  `description` VARCHAR(255),
  `source_organization_id` INT NOT NULL,
  `initial_quantity` DECIMAL(12,3) NOT NULL,
  `unit` ENUM('KG','UNITS') NOT NULL,
  `status` ENUM('CREATED','COLLECTED','IN_TRANSIT','RECEIVED','PROCESSING','PROCESSED','CERTIFIED','ON_HOLD','UNDER_INVESTIGATION','SPLIT','MERGED','REJECTED','CLOSED') NOT NULL,
  `expected_processing_days` INT NOT NULL,
  `created_by` INT NOT NULL,
  `created_at` DATETIME NOT NULL,
  PRIMARY KEY (`batch_id`),
  CONSTRAINT `fk_batch_source_organization_id` FOREIGN KEY (`source_organization_id`) REFERENCES `ORGANIZATION` (`organization_id`),
  CONSTRAINT `fk_batch_created_by` FOREIGN KEY (`created_by`) REFERENCES `USER` (`user_id`),
  CONSTRAINT `chk_batch_1` CHECK (initial_quantity > 0),
  CONSTRAINT `chk_batch_2` CHECK (expected_processing_days > 0)
) ENGINE=InnoDB;

CREATE TABLE `LIFECYCLE_EVENT` (
  `event_id` INT NOT NULL AUTO_INCREMENT,
  `batch_id` VARCHAR(20) NOT NULL,
  `organization_id` INT NOT NULL,
  `facility_id` INT,
  `event_type` ENUM('COLLECTION','TRANSPORTATION','RECEIVING','PROCESSING','RECOVERY','CERTIFICATION') NOT NULL,
  `quantity` DECIMAL(12,3) NOT NULL,
  `unit` ENUM('KG','UNITS') NOT NULL,
  `output_fraction` ENUM('FERROUS','ALUMINIUM','COPPER','PLASTICS','GLASS','PCB_PRECIOUS_METAL_CONC','BLACK_MASS','CRT_LEADED_GLASS','RESIDUE','HAZARDOUS_RESIDUE'),
  `event_timestamp` DATETIME NOT NULL,
  `location` VARCHAR(150),
  `vehicle_number` VARCHAR(15),
  `recorded_by` INT NOT NULL,
  `recorded_at` DATETIME NOT NULL,
  `remarks` VARCHAR(500),
  PRIMARY KEY (`event_id`),
  CONSTRAINT `fk_lifecycle_event_batch_id` FOREIGN KEY (`batch_id`) REFERENCES `BATCH` (`batch_id`),
  CONSTRAINT `fk_lifecycle_event_organization_id` FOREIGN KEY (`organization_id`) REFERENCES `ORGANIZATION` (`organization_id`),
  CONSTRAINT `fk_lifecycle_event_facility_id` FOREIGN KEY (`facility_id`) REFERENCES `FACILITY` (`facility_id`),
  CONSTRAINT `fk_lifecycle_event_recorded_by` FOREIGN KEY (`recorded_by`) REFERENCES `USER` (`user_id`),
  CONSTRAINT `chk_lifecycle_event_1` CHECK (quantity >= 0)
) ENGINE=InnoDB;

CREATE TABLE `BATCH_RELATIONSHIP` (
  `relationship_id` INT NOT NULL AUTO_INCREMENT,
  `parent_batch_id` VARCHAR(20) NOT NULL,
  `child_batch_id` VARCHAR(20) NOT NULL,
  `relationship_type` ENUM('SPLIT','MERGE') NOT NULL,
  `transferred_quantity` DECIMAL(12,3) NOT NULL,
  `relationship_date` DATETIME NOT NULL,
  `recorded_by` INT NOT NULL,
  `remarks` VARCHAR(500),
  PRIMARY KEY (`relationship_id`),
  UNIQUE KEY `uq_batch_relationship_1` (`parent_batch_id`,`child_batch_id`,`relationship_type`),
  CONSTRAINT `fk_batch_relationship_parent_batch_id` FOREIGN KEY (`parent_batch_id`) REFERENCES `BATCH` (`batch_id`),
  CONSTRAINT `fk_batch_relationship_child_batch_id` FOREIGN KEY (`child_batch_id`) REFERENCES `BATCH` (`batch_id`),
  CONSTRAINT `fk_batch_relationship_recorded_by` FOREIGN KEY (`recorded_by`) REFERENCES `USER` (`user_id`),
  CONSTRAINT `chk_batch_relationship_1` CHECK (parent_batch_id <> child_batch_id),
  CONSTRAINT `chk_batch_relationship_2` CHECK (transferred_quantity > 0)
) ENGINE=InnoDB;

CREATE TABLE `EVIDENCE` (
  `evidence_id` INT NOT NULL AUTO_INCREMENT,
  `batch_id` VARCHAR(20) NOT NULL,
  `event_id` INT,
  `document_type` ENUM('COLLECTION_RECEIPT','TRANSPORT_MANIFEST','E_WAY_BILL','WEIGHBRIDGE_SLIP','RECEIVING_REPORT','PROCESSING_REPORT','EPR_CERTIFICATE','PHOTO','OTHER') NOT NULL,
  `file_name` VARCHAR(255) NOT NULL,
  `mime_type` VARCHAR(80) NOT NULL,
  `file_size_bytes` INT NOT NULL,
  `sha256_hash` CHAR(64) NOT NULL,
  `mongo_document_id` CHAR(24) NOT NULL,
  `uploaded_by` INT NOT NULL,
  `uploaded_at` DATETIME NOT NULL,
  `ocr_status` ENUM('NOT_APPLICABLE','PENDING','EXTRACTED','REVIEWED','FAILED') NOT NULL,
  `integrity_status` ENUM('NOT_CHECKED','MATCH','MISMATCH') NOT NULL,
  `last_verified_at` DATETIME,
  PRIMARY KEY (`evidence_id`),
  UNIQUE KEY `uq_evidence_mongo_document_id` (`mongo_document_id`),
  CONSTRAINT `fk_evidence_batch_id` FOREIGN KEY (`batch_id`) REFERENCES `BATCH` (`batch_id`),
  CONSTRAINT `fk_evidence_event_id` FOREIGN KEY (`event_id`) REFERENCES `LIFECYCLE_EVENT` (`event_id`),
  CONSTRAINT `fk_evidence_uploaded_by` FOREIGN KEY (`uploaded_by`) REFERENCES `USER` (`user_id`),
  CONSTRAINT `chk_evidence_1` CHECK (file_size_bytes > 0)
) ENGINE=InnoDB;

CREATE TABLE `EPR_CERTIFICATE` (
  `certificate_id` INT NOT NULL AUTO_INCREMENT,
  `certificate_number` VARCHAR(40) NOT NULL,
  `issuing_organization_id` INT NOT NULL,
  `producer_organization_id` INT,
  `material_category` ENUM('ITEW','CEEW','LSEEW','EETW','MDW','LIW','BATTERY') NOT NULL,
  `certified_quantity` DECIMAL(12,3) NOT NULL,
  `issue_date` DATE NOT NULL,
  `expiry_date` DATE NOT NULL,
  `status` ENUM('ACTIVE','EXPIRED','REVOKED','FULLY_CLAIMED') NOT NULL,
  PRIMARY KEY (`certificate_id`),
  UNIQUE KEY `uq_epr_certificate_1` (`certificate_number`,`issuing_organization_id`),
  CONSTRAINT `fk_epr_certificate_issuing_organization_id` FOREIGN KEY (`issuing_organization_id`) REFERENCES `ORGANIZATION` (`organization_id`),
  CONSTRAINT `fk_epr_certificate_producer_organization_id` FOREIGN KEY (`producer_organization_id`) REFERENCES `ORGANIZATION` (`organization_id`),
  CONSTRAINT `chk_epr_certificate_1` CHECK (certified_quantity > 0),
  CONSTRAINT `chk_epr_certificate_2` CHECK (expiry_date >= issue_date)
) ENGINE=InnoDB;

CREATE TABLE `CERTIFICATE_CLAIM` (
  `claim_id` INT NOT NULL AUTO_INCREMENT,
  `certificate_id` INT NOT NULL,
  `batch_id` VARCHAR(20) NOT NULL,
  `claimed_by_organization_id` INT NOT NULL,
  `claimed_quantity` DECIMAL(12,3) NOT NULL,
  `claim_date` DATETIME NOT NULL,
  `claim_status` ENUM('PENDING','ACCEPTED','FLAGGED','REJECTED') NOT NULL,
  `remarks` VARCHAR(500),
  PRIMARY KEY (`claim_id`),
  CONSTRAINT `fk_certificate_claim_certificate_id` FOREIGN KEY (`certificate_id`) REFERENCES `EPR_CERTIFICATE` (`certificate_id`),
  CONSTRAINT `fk_certificate_claim_batch_id` FOREIGN KEY (`batch_id`) REFERENCES `BATCH` (`batch_id`),
  CONSTRAINT `fk_certificate_claim_claimed_by_organization_id` FOREIGN KEY (`claimed_by_organization_id`) REFERENCES `ORGANIZATION` (`organization_id`),
  CONSTRAINT `chk_certificate_claim_1` CHECK (claimed_quantity > 0)
) ENGINE=InnoDB;

CREATE TABLE `RECONCILIATION_FINDING` (
  `finding_id` INT NOT NULL AUTO_INCREMENT,
  `batch_id` VARCHAR(20) NOT NULL,
  `event_id` INT,
  `evidence_id` INT,
  `claim_id` INT,
  `facility_id` INT,
  `finding_type` ENUM('QUANTITY_MISMATCH','MASS_BALANCE','TIMESTAMP_INCONSISTENCY','MISSING_EVENT','OVERDUE_STAGE','INVALID_LINEAGE','CAPACITY_VIOLATION','UNAUTHORIZED_MATERIAL','EXPIRED_AUTHORIZATION','SUSPENDED_STAKEHOLDER','DUPLICATE_CERTIFICATE_CLAIM','DUPLICATE_CERTIFICATE_NUMBER','CERTIFICATE_OVERCLAIM','INVALID_CERTIFICATE','MISSING_EVIDENCE','EVIDENCE_HASH_MISMATCH','EVIDENCE_VALUE_MISMATCH','DUPLICATE_EVIDENCE','UNIT_INCONSISTENCY','INCOMPLETE_RECORD','VEHICLE_CONFLICT') NOT NULL,
  `severity` ENUM('LOW','MEDIUM','HIGH','CRITICAL') NOT NULL,
  `expected_value` DECIMAL(12,3),
  `recorded_value` DECIMAL(12,3),
  `difference_value` DECIMAL(12,3),
  `description` VARCHAR(500) NOT NULL,
  `detected_by` ENUM('SYSTEM','USER') NOT NULL,
  `detected_by_user_id` INT,
  `detected_at` DATETIME NOT NULL,
  `status` ENUM('OPEN','UNDER_INVESTIGATION','RESOLVED','DISMISSED','ESCALATED') NOT NULL,
  PRIMARY KEY (`finding_id`),
  CONSTRAINT `fk_reconciliation_finding_batch_id` FOREIGN KEY (`batch_id`) REFERENCES `BATCH` (`batch_id`),
  CONSTRAINT `fk_reconciliation_finding_event_id` FOREIGN KEY (`event_id`) REFERENCES `LIFECYCLE_EVENT` (`event_id`),
  CONSTRAINT `fk_reconciliation_finding_evidence_id` FOREIGN KEY (`evidence_id`) REFERENCES `EVIDENCE` (`evidence_id`),
  CONSTRAINT `fk_reconciliation_finding_claim_id` FOREIGN KEY (`claim_id`) REFERENCES `CERTIFICATE_CLAIM` (`claim_id`),
  CONSTRAINT `fk_reconciliation_finding_facility_id` FOREIGN KEY (`facility_id`) REFERENCES `FACILITY` (`facility_id`),
  CONSTRAINT `fk_reconciliation_finding_detected_by_user_id` FOREIGN KEY (`detected_by_user_id`) REFERENCES `USER` (`user_id`)
) ENGINE=InnoDB;

CREATE TABLE `INVESTIGATION` (
  `investigation_id` INT NOT NULL AUTO_INCREMENT,
  `finding_id` INT NOT NULL,
  `assigned_to` INT NOT NULL,
  `assigned_by` INT,
  `status` ENUM('ASSIGNED','IN_PROGRESS','AWAITING_EVIDENCE','REASSIGNED','CLOSED') NOT NULL,
  `opened_at` DATETIME NOT NULL,
  `closed_at` DATETIME,
  `outcome` ENUM('DATA_ENTRY_ERROR','TARE_WEIGHT_ERROR','WEIGHBRIDGE_CALIBRATION','PARTIAL_UNLOADING','PROCESS_LOSS_EXPLAINED','EVIDENCE_SUBMITTED_LATE','LATE_REGISTRATION','MATERIAL_DIVERSION_SUSPECTED','DOCUMENT_TAMPERING_SUSPECTED','REFERRED_TO_REGULATOR','NO_ISSUE','INCONCLUSIVE'),
  `root_cause_stage` ENUM('COLLECTION','TRANSPORTATION','RECEIVING','PROCESSING','RECOVERY','CERTIFICATION'),
  `notes` VARCHAR(1000),
  PRIMARY KEY (`investigation_id`),
  CONSTRAINT `fk_investigation_finding_id` FOREIGN KEY (`finding_id`) REFERENCES `RECONCILIATION_FINDING` (`finding_id`),
  CONSTRAINT `fk_investigation_assigned_to` FOREIGN KEY (`assigned_to`) REFERENCES `USER` (`user_id`),
  CONSTRAINT `fk_investigation_assigned_by` FOREIGN KEY (`assigned_by`) REFERENCES `USER` (`user_id`),
  CONSTRAINT `chk_investigation_1` CHECK (closed_at IS NULL OR closed_at >= opened_at)
) ENGINE=InnoDB;

CREATE TABLE `RISK_ASSESSMENT` (
  `assessment_id` INT NOT NULL AUTO_INCREMENT,
  `batch_id` VARCHAR(20) NOT NULL,
  `risk_score` DECIMAL(5,4) NOT NULL,
  `delay_probability` DECIMAL(5,4) NOT NULL,
  `predicted_delay_days` INT,
  `contributing_factors` JSON NOT NULL,
  `model_version` VARCHAR(20) NOT NULL,
  `assessed_at` DATETIME NOT NULL,
  PRIMARY KEY (`assessment_id`),
  CONSTRAINT `fk_risk_assessment_batch_id` FOREIGN KEY (`batch_id`) REFERENCES `BATCH` (`batch_id`),
  CONSTRAINT `chk_risk_assessment_1` CHECK (risk_score BETWEEN 0 AND 1),
  CONSTRAINT `chk_risk_assessment_2` CHECK (delay_probability BETWEEN 0 AND 1)
) ENGINE=InnoDB;

CREATE TABLE `RECOMMENDATION` (
  `recommendation_id` INT NOT NULL AUTO_INCREMENT,
  `batch_id` VARCHAR(20) NOT NULL,
  `finding_id` INT,
  `recommendation_type` ENUM('REQUEST_EVIDENCE','RECHECK_QUANTITY','INVESTIGATE_DISCREPANCY','INVESTIGATE_CLAIM','REVIEW_CAPACITY','REALLOCATE_FACILITY','PRIORITIZE_BATCH','CORRECTIVE_ACTION','MONITOR_STAKEHOLDER','VERIFY_TIMESTAMPS') NOT NULL,
  `priority` ENUM('LOW','MEDIUM','HIGH','URGENT') NOT NULL,
  `description` VARCHAR(500) NOT NULL,
  `suggested_facility_id` INT,
  `source` ENUM('SYSTEM','USER') NOT NULL,
  `created_by` INT,
  `created_at` DATETIME NOT NULL,
  `status` ENUM('PENDING','ACCEPTED','REJECTED','IMPLEMENTED','EXPIRED') NOT NULL,
  `actioned_by` INT,
  `actioned_at` DATETIME,
  PRIMARY KEY (`recommendation_id`),
  CONSTRAINT `fk_recommendation_batch_id` FOREIGN KEY (`batch_id`) REFERENCES `BATCH` (`batch_id`),
  CONSTRAINT `fk_recommendation_finding_id` FOREIGN KEY (`finding_id`) REFERENCES `RECONCILIATION_FINDING` (`finding_id`),
  CONSTRAINT `fk_recommendation_suggested_facility_id` FOREIGN KEY (`suggested_facility_id`) REFERENCES `FACILITY` (`facility_id`),
  CONSTRAINT `fk_recommendation_created_by` FOREIGN KEY (`created_by`) REFERENCES `USER` (`user_id`),
  CONSTRAINT `fk_recommendation_actioned_by` FOREIGN KEY (`actioned_by`) REFERENCES `USER` (`user_id`)
) ENGINE=InnoDB;

CREATE TABLE `AUDIT_LOG` (
  `log_id` BIGINT NOT NULL AUTO_INCREMENT,
  `user_id` INT,
  `action` VARCHAR(50) NOT NULL,
  `entity_type` VARCHAR(40) NOT NULL,
  `entity_id` VARCHAR(40),
  `old_value` JSON,
  `new_value` JSON,
  `ip_address` VARCHAR(45),
  `logged_at` DATETIME NOT NULL,
  PRIMARY KEY (`log_id`),
  CONSTRAINT `fk_audit_log_user_id` FOREIGN KEY (`user_id`) REFERENCES `USER` (`user_id`)
) ENGINE=InnoDB;

CREATE OR REPLACE VIEW v_risk_assessment AS
SELECT ra.*,
       CASE WHEN ra.risk_score >= 0.85 THEN 'CRITICAL'
            WHEN ra.risk_score >= 0.65 THEN 'HIGH'
            WHEN ra.risk_score >= 0.35 THEN 'MEDIUM'
            ELSE 'LOW' END AS risk_category
FROM RISK_ASSESSMENT ra;
