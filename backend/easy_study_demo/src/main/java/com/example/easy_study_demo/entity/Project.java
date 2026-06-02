package com.example.easy_study_demo.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.io.Serializable;
import java.time.LocalDateTime;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Getter;
import lombok.Setter;

/**
 * <p>
 * 项目主表 - 记录用户输入的 GitHub 仓库基础信息以及大模型结论
 * </p>
 *
 * @author Developer
 * @since 2026-03-28
 */
@Getter
@Setter
@TableName("project")
@Schema(name = "Project", description = "项目主表 - 记录用户输入的 GitHub 仓库基础信息以及大模型结论")
public class Project implements Serializable {

    private static final long serialVersionUID = 1L;

    @Schema(description = "项目的全局唯一ID")
    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    @Schema(description = "用户提交的 GitHub 仓库链接（仅 GitHub 导入时使用）")
    @TableField("github_url")
    private String githubUrl;

    @Schema(description = "项目来源类型：github- GitHub 导入，local-本地上传")
    @TableField("source_type")
    private String sourceType;

    @Schema(description = "项目来源路径：GitHub URL 或本地文件路径")
    @TableField("source_path")
    private String sourcePath;

    @Schema(description = "项目文件哈希值（ZIP MD5 或 Git Commit SHA），用于重复检测")
    @TableField("file_hash")
    private String fileHash;

    @Schema(description = "项目名称（如 hmdp、flutter_travel）")
    @TableField("project_name")
    private String projectName;

    @Schema(description = "AI 解析出的技术栈（如 'Java/SpringBoot'）")
    @TableField("tech_stack")
    private String techStack;

    @Schema(description = "AI 提取的核心组件数组（如 ['Redis', 'MySQL']）")
    @TableField("core_components")
    private String coreComponents;

    @Schema(description = "不超过50字的项目白话文简介")
    @TableField("summary")
    private String summary;

    @Schema(description = "解析状态机：0-排队中, 1-拉取中, 2-AI解析中, 3-完成, 4-失败")
    @TableField("status")
    private Byte status;

    @Schema(description = "是否为平台支持的标准结构，用于后续流程阻断")
    @TableField("is_standard")
    private Boolean isStandard;

    @Schema(description = "AI 生成的 Markdown 文档存储路径（由 Python 引擎回调写入，仅存路径不存内容）")
    @TableField("document_path")
    private String documentPath;

    @TableField("created_at")
    private LocalDateTime createdAt;

    @TableField("updated_at")
    private LocalDateTime updatedAt;
}
