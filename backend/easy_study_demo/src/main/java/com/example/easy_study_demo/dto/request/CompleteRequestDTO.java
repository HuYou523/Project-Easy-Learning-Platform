package com.example.easy_study_demo.dto.request;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import lombok.Data;

import java.util.List;

@Data
@Schema(description = "Python 引擎回调完成请求体（轻量模式：仅传文件路径，不传文本内容）")
public class CompleteRequestDTO {

    @Schema(description = "当前分析的源码文件相对路径，失败回调时可能为空", example = "src/main/java/com/example/controller/UserController.java")
    private String filePath;

    @NotBlank(message = "状态不能为空")
    @Pattern(regexp = "^(success|failed)$", message = "状态只能是 success 或 failed")
    @Schema(description = "解析结果状态：success-成功, failed-失败", example = "success")
    private String status;

    @Schema(description = "错误信息（仅 failed 时有值）", example = "ConnectionError: LLM API 不可用")
    private String errorMessage;

    @Schema(description = "源码文件列表")
    private List<FileInfo> fileList;

    @Schema(description = "代码逻辑块列表（带行号绑定的结构化解析结果）")
    private List<ChunkInfo> chunkList;

    @Schema(description = "文件概要列表（每个文件的模块名、一句话概括、生活类比）")
    private List<FileSummaryInfo> summaryList;

    @Schema(description = "文件 FAQ 列表（每个文件的初学者常见问答）")
    private List<FileFaqInfo> faqList;

    @Schema(description = "术语字典列表（从源码中提取的框架级专有名词及其白话释义）")
    private List<TermInfo> termList;

    @Data
    @Schema(description = "文件信息")
    public static class FileInfo {
        @Schema(description = "文件相对路径")
        private String filePath;

        @Schema(description = "文件角色描述")
        private String role;

        @Schema(description = "重要性等级：高/中/低")
        private String importanceLevel;
    }

    @Data
    @Schema(description = "代码逻辑块信息（带源码行号绑定）")
    public static class ChunkInfo {
        @Schema(description = "所属文件相对路径")
        private String filePath;

        @Schema(description = "逻辑块标题")
        private String chunkTitle;

        @Schema(description = "通俗易懂的大白话解释")
        private String explanation;

        @Schema(description = "起始行号（1-based）")
        private Integer startLine;

        @Schema(description = "结束行号（1-based）")
        private Integer endLine;

        @Schema(description = "初学者易踩坑点")
        private String beginnerTrap;

        @Schema(description = "是否为核心业务逻辑")
        private Boolean isCoreLogic;
    }

    @Data
    @Schema(description = "文件概要信息")
    public static class FileSummaryInfo {
        @Schema(description = "文件相对路径")
        private String filePath;

        @Schema(description = "模块名称")
        private String moduleName;

        @Schema(description = "不超过20字的一句话概括")
        private String oneLineSummary;

        @Schema(description = "用生活事物进行通俗类比")
        private String lifeAnalogy;
    }

    @Data
    @Schema(description = "文件 FAQ 信息")
    public static class FileFaqInfo {
        @Schema(description = "文件相对路径")
        private String filePath;

        @Schema(description = "常见小白疑问")
        private String question;

        @Schema(description = "对应解答")
        private String answer;
    }

    @Data
    @Schema(description = "术语字典信息")
    public static class TermInfo {
        @Schema(description = "提取出的术语词汇（如 'AOP', 'StatefulWidget'）")
        private String termKeyword;

        @Schema(description = "不超过30个字的极简白话文定义")
        private String definition;
    }
}
