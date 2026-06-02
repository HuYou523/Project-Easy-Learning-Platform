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
 * 项目文件表 - 用于在左侧边栏渲染"全局项目地图"和结构化树状图
 * </p>
 *
 * @author Developer
 * @since 2026-03-28
 */
@Getter
@Setter
@TableName("project_file")
@Schema(name = "ProjectFile", description = "项目文件表 - 用于在左侧边栏渲染'全局项目地图'和结构化树状图")
public class ProjectFile implements Serializable {

    private static final long serialVersionUID = 1L;

    @Schema(description = "文件节点唯一ID")
    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    @Schema(description = "关联的项目ID")
    @TableField("project_id")
    private Long projectId;

    @Schema(description = "文件的完整相对路径（如 src/main/.../Application.java）")
    @TableField("file_path")
    private String filePath;

    @Schema(description = "AI 标记的文件角色（如'启动入口'、'核心路由'等）")
    @TableField("role")
    private String role;

    @Schema(description = "重要性评级（高/中/低），用于指导阅读顺序")
    @TableField("importance_level")
    private String importanceLevel;

    @TableField("created_at")
    private LocalDateTime createdAt;
}
