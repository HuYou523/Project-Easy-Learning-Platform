package com.example.easy_study_demo.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
@Schema(description = "AI 解析任务进度响应")
public class TaskProgressResponse {

    @Schema(description = "项目ID")
    private Long projectId;

    @Schema(description = "Python 引擎任务ID")
    private String pythonTaskId;

    @Schema(description = "任务状态: PENDING / RUNNING / SUCCESS / FAILED")
    private String status;

    @Schema(description = "进度百分比 0-100")
    private Integer progress;

    @Schema(description = "当前阶段说明")
    private String message;

    @Schema(description = "错误详情（仅 FAILED 时有值）")
    private String error;

    @Schema(description = "输出目录路径（仅 SUCCESS 时有值）")
    private String outputDir;

    @Schema(description = "文档结果路径（来自数据库）")
    private String docResultPath;

    @Schema(description = "已耗时秒数")
    private Double elapsedSeconds;
}
