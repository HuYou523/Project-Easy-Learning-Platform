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
@Schema(description = "项目导入响应")
public class ProjectImportResponse {

    @Schema(description = "项目ID")
    private Long projectId;

    @Schema(description = "项目名称")
    private String projectName;

    @Schema(description = "本地存储路径")
    private String localPath;

    @Schema(description = "导入状态：0-排队中, 1-处理中, 2-完成, 3-失败")
    private Integer status;

    @Schema(description = "提示信息")
    private String message;

    @Schema(description = "是否为重复项目（已存在相同Hash）")
    private Boolean isDuplicate;

    @Schema(description = "历史任务状态（仅 isDuplicate=true 时有值）：SUCCESS / FAILED")
    private String historyStatus;

    @Schema(description = "AI 解析任务ID（用于前端轮询）")
    private String taskId;
}
