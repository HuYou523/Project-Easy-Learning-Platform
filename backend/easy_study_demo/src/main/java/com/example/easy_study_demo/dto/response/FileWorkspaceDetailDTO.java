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
@Schema(name = "FileWorkspaceDetailDTO", description = "文件工作区详情聚合响应 - 右侧 AI 解析面板专用")
public class FileWorkspaceDetailDTO {

    @Schema(description = "文件ID")
    private Long fileId;

    @Schema(description = "文件相对路径")
    private String filePath;

    @Schema(description = "完整源码字符串")
    private String sourceCode;

    @Schema(description = "文件概要列表（通常只有一条记录）")
    private List<FileSummaryItem> summaries;

    @Schema(description = "代码逻辑分块列表（带行号绑定，按 startLine 升序）")
    private List<FileChunkItem> chunks;

    @Schema(description = "初学者常见问答列表")
    private List<FileFaqItem> faqs;

    @Data
    @Builder
    @NoArgsConstructor
    @AllArgsConstructor
    @Schema(name = "FileSummaryItem", description = "文件概要项")
    public static class FileSummaryItem {

        @Schema(description = "模块名称（如：用户认证模块）")
        private String moduleName;

        @Schema(description = "不超过20字的一句话概括")
        private String oneLineSummary;

        @Schema(description = "用生活事物进行通俗类比")
        private String lifeAnalogy;
    }

    @Data
    @Builder
    @NoArgsConstructor
    @AllArgsConstructor
    @Schema(name = "FileChunkItem", description = "代码逻辑分块项")
    public static class FileChunkItem {

        @Schema(description = "代码块ID")
        private Long id;

        @Schema(description = "逻辑块标题")
        private String chunkTitle;

        @Schema(description = "通俗易懂的大白话解释")
        private String explanation;

        @Schema(description = "源码起始行号（1-based）")
        private Integer startLine;

        @Schema(description = "源码结束行号（1-based）")
        private Integer endLine;

        @Schema(description = "初学者易踩坑点")
        private String beginnerTrap;

        @Schema(description = "是否为核心业务逻辑")
        private Boolean isCoreLogic;
    }

    @Data
    @Builder
    @NoArgsConstructor
    @AllArgsConstructor
    @Schema(name = "FileFaqItem", description = "初学者常见问答项")
    public static class FileFaqItem {

        @Schema(description = "常见小白疑问")
        private String question;

        @Schema(description = "对应解答")
        private String answer;
    }
}
