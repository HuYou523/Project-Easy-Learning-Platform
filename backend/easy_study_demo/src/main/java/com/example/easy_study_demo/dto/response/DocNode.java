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
@Schema(name = "DocNode", description = "文档目录树节点")
public class DocNode {

    @Schema(description = "文件名或标题")
    private String label;

    @Schema(description = "相对路径")
    private String path;

    @Schema(description = "是否为文件节点")
    private Boolean isLeaf;

    @Schema(description = "子节点")
    private List<DocNode> children;
}
