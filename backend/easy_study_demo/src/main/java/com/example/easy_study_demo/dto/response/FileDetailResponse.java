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
@Schema(name = "FileDetailResponse", description = "沉浸式学习数据聚合响应 - 双屏阅读器专用")
public class FileDetailResponse {

    @Schema(description = "文件相对路径")
    private String filePath;

    @Schema(description = "完整的源码字符串")
    private String fullSourceCode;

    @Schema(description = "文件概要信息")
    private SummaryInfo summaryInfo;

    @Schema(description = "代码逻辑分块列表（带行号绑定）")
    private List<ChunkItem> chunks;

    @Schema(description = "初学者常见问答列表")
    private List<FaqItem> faqs;

    @Data
    @Builder
    @NoArgsConstructor
    @AllArgsConstructor
    @Schema(name = "SummaryInfo", description = "文件概要信息")
    public static class SummaryInfo {

        @Schema(description = "模块名称")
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
    @Schema(name = "ChunkItem", description = "代码逻辑分块项")
    public static class ChunkItem {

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
    @Schema(name = "FaqItem", description = "初学者常见问答项")
    public static class FaqItem {

        @Schema(description = "常见小白疑问")
        private String question;

        @Schema(description = "对应解答")
        private String answer;
    }
}
