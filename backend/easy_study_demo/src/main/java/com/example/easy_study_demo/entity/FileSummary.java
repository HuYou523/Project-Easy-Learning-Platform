package com.example.easy_study_demo.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import java.io.Serializable;
import java.time.LocalDateTime;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Getter;
import lombok.Setter;

@Getter
@Setter
@TableName("file_summary")
@Schema(name = "FileSummary", description = "文件概要表 - 存储每个源码文件的 AI 结构化概要信息")
public class FileSummary implements Serializable {

    private static final long serialVersionUID = 1L;

    @Schema(description = "主键ID")
    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    @Schema(description = "归属的文件ID")
    @TableField("file_id")
    private Long fileId;

    @Schema(description = "模块名称（如：用户认证模块）")
    @TableField("module_name")
    private String moduleName;

    @Schema(description = "不超过20字的一句话概括")
    @TableField("one_line_summary")
    private String oneLineSummary;

    @Schema(description = "用生活事物进行通俗类比")
    @TableField("life_analogy")
    private String lifeAnalogy;

    @TableField("created_at")
    private LocalDateTime createdAt;
}
