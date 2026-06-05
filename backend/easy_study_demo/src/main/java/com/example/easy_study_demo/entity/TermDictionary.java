package com.example.easy_study_demo.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import com.baomidou.mybatisplus.extension.handlers.JacksonTypeHandler;
import java.io.Serializable;
import java.time.LocalDateTime;
import java.util.Map;
import io.swagger.v3.oas.annotations.media.Schema;
import lombok.Getter;
import lombok.Setter;

/**
 * <p>
 * 全局术语字典表 - 存储框架级专有名词的释义
 * </p>
 *
 * @author Developer
 * @since 2026-03-28
 */
@Getter
@Setter
@TableName(value = "term_dictionary", autoResultMap = true)
@Schema(name = "TermDictionary", description = "全局术语字典表 - 存储框架级专有名词的释义")
public class TermDictionary implements Serializable {

    private static final long serialVersionUID = 1L;

    @Schema(description = "术语唯一ID")
    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    @Schema(description = "提取出的术语词汇（如 'AOP', 'StatefulWidget'）")
    @TableField("term_keyword")
    private String termKeyword;

    @Schema(description = "一致性仲裁动作：MERGE / KEEP_SEPARATE / CONFLICT")
    @TableField("action")
    private String action;

    @Schema(description = "权威定义（KEEP_SEPARATE 时可为 null）")
    @TableField("definition")
    private String definition;

    @Schema(description = "消除歧义后的文件级别名映射（JSON 格式存储）")
    @TableField(value = "disambiguated_aliases", typeHandler = JacksonTypeHandler.class)
    private Map<String, String> disambiguatedAliases;

    @TableField("created_at")
    private LocalDateTime createdAt;
}
