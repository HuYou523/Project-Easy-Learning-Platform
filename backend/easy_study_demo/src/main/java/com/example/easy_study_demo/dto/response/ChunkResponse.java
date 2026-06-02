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
@Schema(name = "ChunkResponse", description = "代码逻辑分块响应")
public class ChunkResponse {

    @Schema(description = "代码块ID")
    private Long id;

    @Schema(description = "代码块标题")
    private String chunkTitle;

    @Schema(description = "AI 生成的解释文本（Markdown 格式）")
    private String explanation;

    @Schema(description = "源码起始行号（1-based）")
    private Integer startLine;

    @Schema(description = "源码结束行号（1-based）")
    private Integer endLine;

    @Schema(description = "是否为核心业务逻辑")
    private Boolean isCoreLogic;
}
