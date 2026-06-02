package com.example.easy_study_demo.dto.ai;

import com.fasterxml.jackson.annotation.JsonProperty;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class AiParseRequest {

    @JsonProperty("project_path")
    private String projectPath;

    @JsonProperty("project_id")
    private String projectId;

    @JsonProperty("action")
    private String action;
}
