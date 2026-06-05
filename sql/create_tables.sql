-- ============================================================
-- Easy Study Helper 数据库创建脚本
-- 数据库: easy_read_db
-- 字符集: utf8mb4
-- 最后更新: 2026-04-21
-- ============================================================

CREATE DATABASE IF NOT EXISTS easy_read_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE easy_read_db;

-- ============================================================
-- 1. 项目主表 (project)
-- 记录用户导入的项目基础信息以及 AI 解析结论
-- ============================================================
CREATE TABLE IF NOT EXISTS `project` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '项目的全局唯一ID',
  `github_url` VARCHAR(500) DEFAULT NULL COMMENT '用户提交的 GitHub 仓库链接（仅 GitHub 导入时使用）',
  `source_type` VARCHAR(20) DEFAULT NULL COMMENT '项目来源类型：github- GitHub 导入，local-本地上传',
  `source_path` VARCHAR(500) DEFAULT NULL COMMENT '项目来源路径：GitHub URL 或本地文件路径',
  `file_hash` VARCHAR(64) DEFAULT NULL COMMENT '项目文件哈希值（ZIP MD5 或 Git Commit SHA），用于重复检测',
  `project_name` VARCHAR(200) NOT NULL COMMENT '项目名称（如 hmdp、flutter_travel）',
  `tech_stack` VARCHAR(200) DEFAULT NULL COMMENT 'AI 解析出的技术栈（如 Java/SpringBoot）',
  `core_components` JSON DEFAULT NULL COMMENT 'AI 提取的核心组件数组（如 ["Redis", "MySQL"]）',
  `summary` VARCHAR(100) DEFAULT NULL COMMENT '不超过50字的项目白话文简介',
  `status` TINYINT NOT NULL COMMENT '解析状态机：0-排队中, 1-拉取中, 2-AI解析中, 3-完成, 4-失败',
  `is_standard` TINYINT(1) DEFAULT 0 COMMENT '是否为平台支持的标准结构，用于后续流程阻断',
  `document_path` VARCHAR(500) DEFAULT NULL COMMENT 'AI 生成的 Markdown 文档存储路径（由 Python 引擎回调写入）',
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_source_type` (`source_type`),
  KEY `idx_source_path` (`source_path`(255)),
  KEY `idx_file_hash` (`file_hash`),
  KEY `idx_project_name` (`project_name`),
  KEY `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='项目主表 - 记录用户输入的 GitHub 仓库基础信息以及大模型结论';

-- ============================================================
-- 2. AI 解析任务表 (ai_parse_task)
-- 记录向 Python AI 引擎提交的分析任务状态
-- ============================================================
CREATE TABLE IF NOT EXISTS `ai_parse_task` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `project_id` BIGINT NOT NULL COMMENT '关联的项目ID',
  `user_id` BIGINT DEFAULT NULL COMMENT '用户ID',
  `repo_url` VARCHAR(500) DEFAULT NULL COMMENT '项目仓库地址',
  `python_task_id` VARCHAR(64) DEFAULT NULL COMMENT 'AI端返回的任务UUID',
  `status` VARCHAR(20) NOT NULL DEFAULT 'PENDING' COMMENT '任务状态：PENDING, RUNNING, SUCCESS, FAILED',
  `progress` INT DEFAULT 0 COMMENT '进度 0-100',
  `doc_result_path` VARCHAR(500) DEFAULT NULL COMMENT '文档结果路径',
  `error_message` TEXT DEFAULT NULL COMMENT '错误信息',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_project_id` (`project_id`),
  KEY `idx_user_id` (`user_id`),
  KEY `idx_python_task_id` (`python_task_id`),
  KEY `idx_status` (`status`),
  CONSTRAINT `fk_ai_parse_task_project` FOREIGN KEY (`project_id`) REFERENCES `project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='AI解析任务表 - 记录向Python引擎提交的分析任务状态';

-- ============================================================
-- 3. 项目文件表 (project_file)
-- 用于在左侧边栏渲染"全局项目地图"和结构化树状图
-- ============================================================
CREATE TABLE IF NOT EXISTS `project_file` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '文件节点唯一ID',
  `project_id` BIGINT NOT NULL COMMENT '关联的项目ID',
  `file_path` VARCHAR(500) NOT NULL COMMENT '文件的完整相对路径（如 src/main/.../Application.java）',
  `role` VARCHAR(100) DEFAULT NULL COMMENT 'AI 标记的文件角色（如"启动入口"、"核心路由"）',
  `importance_level` VARCHAR(20) DEFAULT NULL COMMENT '重要性评级（高/中/低），用于指导阅读顺序',
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_project_id` (`project_id`),
  KEY `idx_file_path` (`file_path`(255)),
  CONSTRAINT `fk_project_file_project` FOREIGN KEY (`project_id`) REFERENCES `project` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='项目文件表 - 用于在左侧边栏渲染"全局项目地图"和结构化树状图';

-- ============================================================
-- 4. 代码逻辑分块表 (file_chunk)
-- 渐进式学习支撑，支撑双屏滚动高亮
-- ============================================================
CREATE TABLE IF NOT EXISTS `file_chunk` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '代码块唯一ID',
  `file_id` BIGINT NOT NULL COMMENT '归属的文件ID',
  `start_line` INT NOT NULL COMMENT '该逻辑块在源码中的起始行号',
  `end_line` INT NOT NULL COMMENT '该逻辑块在源码中的结束行号',
  `chunk_title` VARCHAR(200) NOT NULL COMMENT '一句话概括该代码块的标题',
  `explanation` TEXT NOT NULL COMMENT 'AI 生成的通俗易懂的解释文本，屏蔽噪音语法',
  `is_core_logic` TINYINT(1) DEFAULT 1 COMMENT '区分核心业务逻辑与防御性代码（如日志、异常拦截），供初学者跳过',
  `beginner_trap` VARCHAR(500) DEFAULT NULL COMMENT '初学者易踩坑点（选填）',
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_file_id` (`file_id`),
  CONSTRAINT `fk_file_chunk_file` FOREIGN KEY (`file_id`) REFERENCES `project_file` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='代码逻辑分块表 - 渐进式学习支撑，支撑双屏滚动高亮';

-- ============================================================
-- 4.1 文件概要表 (file_summary)
-- 存储每个源码文件的 AI 结构化概要信息
-- ============================================================
CREATE TABLE IF NOT EXISTS `file_summary` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `file_id` BIGINT NOT NULL COMMENT '归属的文件ID',
  `module_name` VARCHAR(200) DEFAULT NULL COMMENT '模块名称（如：用户认证模块）',
  `one_line_summary` VARCHAR(100) DEFAULT NULL COMMENT '不超过20字的一句话概括',
  `life_analogy` VARCHAR(500) DEFAULT NULL COMMENT '用生活事物进行通俗类比',
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_file_id` (`file_id`),
  CONSTRAINT `fk_file_summary_file` FOREIGN KEY (`file_id`) REFERENCES `project_file` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='文件概要表 - 存储每个源码文件的 AI 结构化概要信息';

-- ============================================================
-- 4.2 文件 FAQ 表 (file_faq)
-- 存储每个源码文件的初学者常见问答
-- ============================================================
CREATE TABLE IF NOT EXISTS `file_faq` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `file_id` BIGINT NOT NULL COMMENT '归属的文件ID',
  `question` VARCHAR(500) NOT NULL COMMENT '常见小白疑问',
  `answer` VARCHAR(1000) NOT NULL COMMENT '对应解答',
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  KEY `idx_file_id` (`file_id`),
  CONSTRAINT `fk_file_faq_file` FOREIGN KEY (`file_id`) REFERENCES `project_file` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='文件 FAQ 表 - 存储每个源码文件的初学者常见问答';

-- ============================================================
-- 5. 全局术语字典表 (term_dictionary)
-- 存储框架级专有名词的释义
-- ============================================================
CREATE TABLE IF NOT EXISTS `term_dictionary` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '术语唯一ID',
  `term_keyword` VARCHAR(100) NOT NULL COMMENT '提取出的术语词汇（如 "AOP", "StatefulWidget"）',
  `definition` VARCHAR(100) NOT NULL COMMENT '不超过30个字的极简白话文定义',
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_term_keyword` (`term_keyword`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='全局术语字典表 - 存储框架级专有名词的释义';

-- ============================================================
-- 6. 用户学习足迹表 (user_progress)
-- 沉淀用户的阅读进度，实现游戏化打卡反馈
-- ============================================================
CREATE TABLE IF NOT EXISTS `user_progress` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '进度记录ID',
  `user_id` BIGINT NOT NULL COMMENT '关联的用户ID',
  `file_id` BIGINT NOT NULL COMMENT '对应的文件/模块ID',
  `is_mastered` TINYINT(1) DEFAULT 0 COMMENT '用户是否点击了"掌握并进入下一章"',
  `mastered_at` DATETIME DEFAULT NULL COMMENT '掌握时间',
  `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_file` (`user_id`, `file_id`),
  KEY `idx_user_id` (`user_id`),
  KEY `idx_file_id` (`file_id`),
  CONSTRAINT `fk_user_progress_file` FOREIGN KEY (`file_id`) REFERENCES `project_file` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户学习足迹表 - 沉淀用户的阅读进度，实现游戏化打卡反馈';

-- ============================================================
-- 数据库迁移脚本（用于升级已有数据库）
-- 以下脚本在已有表结构上执行增量变更，与上方 CREATE TABLE 互不冲突。
-- 如果是全新安装，上方 CREATE TABLE 已包含完整结构，无需执行以下脚本。
-- ============================================================

-- ============================================================
-- 迁移 1: 同步 Consistency Checker 数据契约
-- 新增 action / disambiguated_aliases 字段，放宽 definition 约束
-- ============================================================
ALTER TABLE `term_dictionary`
  MODIFY COLUMN `definition` VARCHAR(1000) DEFAULT NULL COMMENT '权威定义（KEEP_SEPARATE时可为空，最长150字左右）',
  ADD COLUMN `action` VARCHAR(20) DEFAULT NULL COMMENT '仲裁动作：MERGE / KEEP_SEPARATE / CONFLICT' AFTER `term_keyword`,
  ADD COLUMN `disambiguated_aliases` JSON DEFAULT NULL COMMENT '消除歧义后的文件级别名映射' AFTER `definition`;

-- ============================================================
-- 迁移 2: P0 级索引优化
-- project_file 建立联合唯一索引，project 强化哈希防重
-- ============================================================
ALTER TABLE `project_file`
  DROP INDEX `idx_project_id`,
  DROP INDEX `idx_file_path`,
  ADD UNIQUE INDEX `uk_project_filepath` (`project_id`, `file_path`(255)) COMMENT '确保同项目下文件路径唯一并加速查询';

ALTER TABLE `project`
  DROP INDEX `idx_file_hash`,
  ADD UNIQUE INDEX `uk_file_hash` (`file_hash`) COMMENT 'O(1)秒级查重';
