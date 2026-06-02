package com.example.easy_study_demo.dto.request;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import lombok.Data;

@Data
@Schema(description = "GitHub 项目提交请求")
public class ProjectSubmitDTO {

    @NotBlank(message = "GitHub 仓库链接不能为空")
    @Pattern(regexp = "^https?://github\\.com/[\\w-]+/[\\w.-]+(/.*)?$", message = "请输入有效的 GitHub 仓库链接")
    @Schema(description = "GitHub 仓库链接", example = "https://github.com/spring-projects/spring-boot")
    private String githubUrl;

    @Schema(description = "分支名称，默认为 main", example = "main")
    private String branch = "main";
}
