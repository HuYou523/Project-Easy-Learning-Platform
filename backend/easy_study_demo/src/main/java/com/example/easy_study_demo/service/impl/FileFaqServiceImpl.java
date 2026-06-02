package com.example.easy_study_demo.service.impl;

import com.example.easy_study_demo.entity.FileFaq;
import com.example.easy_study_demo.mapper.FileFaqMapper;
import com.example.easy_study_demo.service.IFileFaqService;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import org.springframework.stereotype.Service;

@Service
public class FileFaqServiceImpl extends ServiceImpl<FileFaqMapper, FileFaq> implements IFileFaqService {
}
