package com.example.easy_study_demo.service;

import com.example.easy_study_demo.dto.response.DocNode;
import com.example.easy_study_demo.dto.response.DualPaneData;

import java.util.List;

public interface IProjectDocService {

    List<DocNode> getDocTree(Long projectId);

    String getDocContent(Long projectId, String relativePath);

    DualPaneData getDualPaneData(Long projectId, Long fileId);

    String getSourceCode(Long projectId, Long fileId);
}
