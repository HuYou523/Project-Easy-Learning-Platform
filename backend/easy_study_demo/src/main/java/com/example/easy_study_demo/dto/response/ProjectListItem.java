package com.example.easy_study_demo.dto.response;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.time.LocalDateTime;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
@Schema(description = "项目列表项")
public class ProjectListItem {

    @Schema(description = "项目ID")
    private Long id;

    @Schema(description = "项目名称")
    private String projectName;

    @Schema(description = "项目来源类型：github / local")
    private String sourceType;

    @Schema(description = "解析状态：0-排队中, 1-拉取中, 2-AI解析中, 3-完成, 4-失败")
    private Byte status;

    @Schema(description = "AI 解析出的技术栈")
    private String techStack;

    @Schema(description = "AI 生成的简介")
    private String summary;

    @Schema(description = "创建时间")
    private LocalDateTime createdAt;

    @Schema(description = "更新时间")
    private LocalDateTime updatedAt;
}