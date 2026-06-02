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
@TableName("file_faq")
@Schema(name = "FileFaq", description = "文件 FAQ 表 - 存储每个源码文件的初学者常见问答")
public class FileFaq implements Serializable {

    private static final long serialVersionUID = 1L;

    @Schema(description = "主键ID")
    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    @Schema(description = "归属的文件ID")
    @TableField("file_id")
    private Long fileId;

    @Schema(description = "常见小白疑问")
    @TableField("question")
    private String question;

    @Schema(description = "对应解答")
    @TableField("answer")
    private String answer;

    @TableField("created_at")
    private LocalDateTime createdAt;
}
