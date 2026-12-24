cmake_minimum_required(VERSION 3.16)
project(FrameStudio VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 11)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
set(CMAKE_AUTOUIC ON)
set(CMAKE_AUTORCC ON)

find_package(Qt5 5.12 REQUIRED COMPONENTS Widgets Multimedia MultimediaWidgets)

add_executable(FrameStudio WIN32
    src/main.cpp
    src/mainwindow.cpp
    src/mainwindow.h
    src/projectmodel.cpp
    src/projectmodel.h
    resources.qrc
)

target_link_libraries(FrameStudio PRIVATE
    Qt5::Widgets
    Qt5::Multimedia
    Qt5::MultimediaWidgets
)

if(MSVC)
    target_compile_options(FrameStudio PRIVATE /W3 /O2)
else()
    target_compile_options(FrameStudio PRIVATE -Wall -Wextra -O2)
endif()

install(TARGETS FrameStudio RUNTIME DESTINATION .)
install(FILES README.md AI_GUIDE.md DESTINATION .)
install(DIRECTORY docs/ examples/ DESTINATION .)
