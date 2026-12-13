-- ITAMS database for MySQL 8.0+
-- Creates exactly 7 application tables. Demo records are fictional.
CREATE DATABASE IF NOT EXISTS itams_complete CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE itams_complete;
-- Import this file once into this NEW database. It does not drop or alter existing databases.

CREATE TABLE departments (
 department_id INT AUTO_INCREMENT PRIMARY KEY,
 name VARCHAR(120) NOT NULL UNIQUE,
 description TEXT NOT NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
CREATE TABLE employees (
 employee_id INT AUTO_INCREMENT PRIMARY KEY,
 employee_code VARCHAR(30) NOT NULL UNIQUE,
 first_name VARCHAR(80) NOT NULL,
 last_name VARCHAR(80) NOT NULL DEFAULT '',
 email VARCHAR(254) NOT NULL UNIQUE,
 phone VARCHAR(30) NOT NULL DEFAULT '',
 designation VARCHAR(100) NOT NULL DEFAULT '',
 department_id INT NOT NULL,
 joining_date DATE NULL,
 status VARCHAR(20) NOT NULL DEFAULT 'Active',
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 CONSTRAINT fk_employee_department FOREIGN KEY (department_id) REFERENCES departments(department_id) ON DELETE RESTRICT,
 CONSTRAINT chk_employee_status CHECK (status IN ('Active','Inactive'))
) ENGINE=InnoDB;
CREATE TABLE asset_categories (
 category_id INT AUTO_INCREMENT PRIMARY KEY,
 name VARCHAR(100) NOT NULL UNIQUE,
 description TEXT NOT NULL
) ENGINE=InnoDB;
CREATE TABLE assets (
 asset_id INT AUTO_INCREMENT PRIMARY KEY,
 asset_code VARCHAR(50) NOT NULL UNIQUE,
 name VARCHAR(150) NOT NULL,
 asset_type VARCHAR(20) NOT NULL,
 category_id INT NOT NULL,
 serial_number VARCHAR(100) NOT NULL DEFAULT '',
 purchase_date DATE NOT NULL,
 purchase_cost DECIMAL(12,2) NOT NULL DEFAULT 0.00,
 status VARCHAR(30) NOT NULL DEFAULT 'Available',
 department_id INT NULL,
 location VARCHAR(150) NOT NULL DEFAULT '',
 description TEXT NOT NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 CONSTRAINT fk_asset_category FOREIGN KEY (category_id) REFERENCES asset_categories(category_id) ON DELETE RESTRICT,
 CONSTRAINT fk_asset_department FOREIGN KEY (department_id) REFERENCES departments(department_id) ON DELETE RESTRICT,
 CONSTRAINT chk_asset_type CHECK (asset_type IN ('Personal','Infrastructure')),
 CONSTRAINT chk_asset_cost CHECK (purchase_cost >= 0),
 CONSTRAINT chk_asset_status CHECK (status IN ('Available','Assigned','Under Service','Damaged','Retired'))
) ENGINE=InnoDB;
CREATE TABLE asset_assignments (
 assignment_id INT AUTO_INCREMENT PRIMARY KEY,
 asset_id INT NOT NULL,
 employee_id INT NOT NULL,
 assigned_date DATE NOT NULL,
 expected_return_date DATE NULL,
 actual_return_date DATE NULL,
 status VARCHAR(20) NOT NULL DEFAULT 'Assigned',
 remarks TEXT NOT NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 CONSTRAINT fk_assignment_asset FOREIGN KEY (asset_id) REFERENCES assets(asset_id) ON DELETE RESTRICT,
 CONSTRAINT fk_assignment_employee FOREIGN KEY (employee_id) REFERENCES employees(employee_id) ON DELETE RESTRICT,
 CONSTRAINT chk_assignment_status CHECK (status IN ('Assigned','Returned')),
 INDEX idx_assignment_active (asset_id,status)
) ENGINE=InnoDB;
CREATE TABLE asset_services (
 service_id INT AUTO_INCREMENT PRIMARY KEY,
 asset_id INT NOT NULL,
 vendor VARCHAR(150) NOT NULL,
 service_date DATE NOT NULL,
 warranty_until DATE NULL,
 cost DECIMAL(12,2) NOT NULL DEFAULT 0.00,
 description TEXT NOT NULL,
 status VARCHAR(20) NOT NULL DEFAULT 'Open',
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 CONSTRAINT fk_service_asset FOREIGN KEY (asset_id) REFERENCES assets(asset_id) ON DELETE RESTRICT,
 CONSTRAINT chk_service_cost CHECK (cost >= 0),
 CONSTRAINT chk_service_status CHECK (status IN ('Open','In Progress','Completed'))
) ENGINE=InnoDB;
CREATE TABLE asset_damages (
 damage_id INT AUTO_INCREMENT PRIMARY KEY,
 asset_id INT NOT NULL,
 reported_date DATE NOT NULL,
 reported_by VARCHAR(120) NOT NULL DEFAULT '',
 description TEXT NOT NULL,
 resolution TEXT NOT NULL,
 status VARCHAR(20) NOT NULL DEFAULT 'Reported',
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 CONSTRAINT fk_damage_asset FOREIGN KEY (asset_id) REFERENCES assets(asset_id) ON DELETE RESTRICT,
 CONSTRAINT chk_damage_status CHECK (status IN ('Reported','Under Review','Resolved'))
) ENGINE=InnoDB;

INSERT INTO departments(name,description) VALUES
('Information Technology','IT operations and infrastructure'),('Human Resources','People operations'),('Finance','Accounts and finance'),('Administration','Office administration');
INSERT INTO employees(employee_code,first_name,last_name,email,phone,designation,department_id,joining_date,status) VALUES
('EMP-1001','Rahim','Ahmed','rahim.ahmed@example.com','01710000001','IT Officer',1,'2022-03-10','Active'),
('EMP-1002','Nusrat','Jahan','nusrat.jahan@example.com','01710000002','System Administrator',1,'2021-07-15','Active'),
('EMP-1003','Sakib','Hasan','sakib.hasan@example.com','01710000003','HR Executive',2,'2023-01-05','Active'),
('EMP-1004','Mim','Akter','mim.akter@example.com','01710000004','Accountant',3,'2022-11-20','Active'),
('EMP-1005','Tanvir','Islam','tanvir.islam@example.com','01710000005','Admin Officer',4,'2024-02-01','Active');
INSERT INTO asset_categories(name,description) VALUES
('Laptop','Portable computers'),('Desktop','Desktop computers'),('Monitor','Display devices'),('Network Device','Routers and switches'),('CCTV','Security cameras'),('Peripheral','Keyboard, mouse and accessories');
INSERT INTO assets(asset_code,name,asset_type,category_id,serial_number,purchase_date,purchase_cost,status,department_id,location,description) VALUES
('AST-0001','Dell Latitude 5440','Personal',1,'DL5440-001','2024-01-10',98000,'Assigned',NULL,'','Office laptop'),
('AST-0002','HP ProDesk 400','Personal',2,'HP400-002','2023-08-15',72000,'Available',NULL,'','Desktop workstation'),
('AST-0003','TP-Link Core Switch','Infrastructure',4,'TPL-SW-003','2023-06-01',45000,'Available',1,'Server Room','Core network switch'),
('AST-0004','Hikvision CCTV Camera','Infrastructure',5,'HK-CAM-004','2024-04-12',12500,'Under Service',4,'Main Entrance','Entrance surveillance camera'),
('AST-0005','Samsung 24-inch Monitor','Personal',3,'SAM-MON-005','2024-02-20',18500,'Available',NULL,'','Full HD monitor'),
('AST-0006','Logitech Keyboard','Personal',6,'LOG-KB-006','2024-05-05',2200,'Damaged',NULL,'','USB keyboard');
INSERT INTO asset_assignments(asset_id,employee_id,assigned_date,expected_return_date,actual_return_date,status,remarks) VALUES
(1,1,'2024-02-01',NULL,NULL,'Assigned','Primary work laptop'),
(5,2,'2024-03-10','2024-12-10','2024-12-09','Returned','Monitor returned in good condition');
INSERT INTO asset_services(asset_id,vendor,service_date,warranty_until,cost,description,status) VALUES
(4,'TechCare Services','2025-01-15','2026-01-15',3500,'Camera connection inspection and repair','In Progress');
INSERT INTO asset_damages(asset_id,reported_date,reported_by,description,resolution,status) VALUES
(6,'2025-02-10','IT Helpdesk','Several keys are not responding','','Reported');
