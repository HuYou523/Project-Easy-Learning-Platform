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

@Getter
@Setter
@TableName("ai_parse_task")
@Schema(name = "AiParseTask", description = "AI解析任务表 - 记录向Python引擎提交的分析任务状态")
public class AiParseTask implements Serializable {

    private static final long serialVersionUID = 1L;

    @Schema(description = "主键ID")
    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    @Schema(description = "关联的项目ID")
    @TableField("project_id")
    private Long projectId;

    @Schema(description = "用户ID")
    @TableField("user_id")
    private Long userId;

    @Schema(description = "项目仓库地址")
    @TableField("repo_url")
    private String repoUrl;

    @Schema(description = "AI端返回的任务UUID")
    @TableField("python_task_id")
    private String pythonTaskId;

    @Schema(description = "任务状态：PENDING, RUNNING, SUCCESS, FAILED")
    @TableField("status")
    private String status;

    @Schema(description = "进度 0-100")
    @TableField("progress")
    private Integer progress;

    @Schema(description = "文档结果路径")
    @TableField("doc_result_path")
    private String docResultPath;

    @Schema(description = "错误信息")
    @TableField("error_message")
    private String errorMessage;

    @Schema(description = "创建时间")
    @TableField("create_time")
    private LocalDateTime createTime;

    @Schema(description = "更新时间")
    @TableField("update_time")
    private LocalDateTime updateTime;
}
