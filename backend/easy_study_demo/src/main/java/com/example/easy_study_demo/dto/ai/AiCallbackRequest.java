package com.example.easy_study_demo.dto.ai;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.List;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
@Schema(description = "AI引擎回调请求体")
public class AiCallbackRequest {

    @Schema(description = "Python引擎返回的任务UUID", example = "5b0b6abb")
    private String pythonTaskId;

    @Schema(description = "任务状态：success/failed", example = "success")
    private String status;

    @Schema(description = "进度 0-100", example = "100")
    private Integer progress;

    @Schema(description = "文档结果路径", example = "/app/storage/generated/5b0b6abb")
    private String filePath;

    @Schema(description = "错误信息")
    private String errorMessage;

    @Schema(description = "源码文件列表")
    private List<FileInfo> fileList;

    @Data
    @Builder
    @NoArgsConstructor
    @AllArgsConstructor
    @Schema(description = "文件信息")
    public static class FileInfo {
        @Schema(description = "文件相对路径")
        private String filePath;

        @Schema(description = "文件角色描述")
        private String role;

        @Schema(description = "重要性等级：高/中/低")
        private String importanceLevel;
    }
}
