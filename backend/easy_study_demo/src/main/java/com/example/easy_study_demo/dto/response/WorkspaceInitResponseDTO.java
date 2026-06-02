package com.example.easy_study_demo.dto.response;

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
@Schema(name = "WorkspaceInitResponseDTO", description = "工作区初始化聚合响应 - 前端三栏布局首次加载专用")
public class WorkspaceInitResponseDTO {

    @Schema(description = "项目ID")
    private Long projectId;

    @Schema(description = "项目名称")
    private String projectName;

    @Schema(description = "技术栈（如 Java/SpringBoot）")
    private String techStack;

    @Schema(description = "项目白话文简介")
    private String summary;

    @Schema(description = "全局总览 Markdown 内容（来自 00_Project_Overview.md）")
    private String globalOverview;

    @Schema(description = "项目文件的扁平列表，前端据此构建目录树")
    private List<FileNodeDTO> fileList;

    @Data
    @Builder
    @NoArgsConstructor
    @AllArgsConstructor
    @Schema(name = "FileNodeDTO", description = "文件节点 - 扁平列表中的单个文件项")
    public static class FileNodeDTO {

        @Schema(description = "文件ID（对应 project_file 表主键）")
        private Long fileId;

        @Schema(description = "文件完整相对路径（如 src/main/java/com/example/Main.java）")
        private String filePath;

        @Schema(description = "文件名（如 Main.java）")
        private String fileName;

        @Schema(description = "AI 标记的文件角色（如'启动入口'、'核心路由'）")
        private String role;

        @Schema(description = "重要性评级：高/中/低")
        private String importanceLevel;
    }
}
