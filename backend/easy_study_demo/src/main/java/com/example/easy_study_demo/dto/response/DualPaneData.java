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
@Schema(name = "DualPaneData", description = "双屏联动阅读数据")
public class DualPaneData {

    @Schema(description = "源码文件完整内容")
    private String sourceCode;

    @Schema(description = "源码文件路径")
    private String filePath;

    @Schema(description = "代码逻辑分块列表")
    private List<ChunkResponse> chunks;
}
