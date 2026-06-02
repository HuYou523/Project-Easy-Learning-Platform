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

/**
 * <p>
 * 代码逻辑分块表 - 渐进式学习支撑，支撑双屏滚动高亮
 * </p>
 *
 * @author Developer
 * @since 2026-03-28
 */
@Getter
@Setter
@TableName("file_chunk")
@Schema(name = "FileChunk", description = "代码逻辑分块表 - 渐进式学习支撑，支撑双屏滚动高亮")
public class FileChunk implements Serializable {

    private static final long serialVersionUID = 1L;

    @Schema(description = "代码块唯一ID")
    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    @Schema(description = "归属的文件ID")
    @TableField("file_id")
    private Long fileId;

    @Schema(description = "该逻辑块在源码中的起始行号")
    @TableField("start_line")
    private Integer startLine;

    @Schema(description = "该逻辑块在源码中的结束行号")
    @TableField("end_line")
    private Integer endLine;

    @Schema(description = "一句话概括该代码块的标题")
    @TableField("chunk_title")
    private String chunkTitle;

    @Schema(description = "AI 生成的通俗易懂的解释文本，屏蔽噪音语法")
    @TableField("explanation")
    private String explanation;

    @Schema(description = "区分核心业务逻辑与防御性代码（如日志、异常拦截），供初学者跳过")
    @TableField("is_core_logic")
    private Boolean isCoreLogic;

    @Schema(description = "初学者易踩坑点")
    @TableField("beginner_trap")
    private String beginnerTrap;

    @TableField("created_at")
    private LocalDateTime createdAt;
}
