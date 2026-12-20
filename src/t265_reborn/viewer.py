"""Reusable offline Plotly renderer. No server, CDN, telemetry or image upload."""
from pathlib import Path
import numpy as np


def build_figure(frames, depths, rows, occupied, trajectory=None,
                 title='T265 Reborn — offline replay', trajectory_epochs=None, map_epoch=None):
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
    figure=make_subplots(rows=2,cols=3,specs=[[{}, {}, {}],[{'type':'scene','colspan':2},None,{}]],
        subplot_titles=('Left grayscale','Z-depth (m); gaps invalid','Validity','Trajectory / occupied voxels','Timing and decisions'))
    last=depths[-1]
    figure.add_trace(go.Heatmap(z=frames[-1].left,colorscale='Gray',showscale=False),row=1,col=1)
    figure.add_trace(go.Heatmap(z=last.depth,colorscale='Viridis',colorbar={
        'orientation':'h','x':.5,'xanchor':'center','len':.28,'y':.49,'thickness':12}),row=1,col=2)
    figure.add_trace(go.Heatmap(z=last.valid.astype(int),zmin=0,zmax=1,showscale=False),row=1,col=3)
    poses=np.asarray(trajectory)[:,1:] if trajectory else np.empty((0,3))
    selected_epoch=map_epoch
    if trajectory_epochs is not None:
        if len(trajectory_epochs)!=len(poses) or any(
                isinstance(epoch,bool) or not isinstance(epoch,(int,np.integer)) or epoch<0
                for epoch in trajectory_epochs):
            raise ValueError('Trajectory requires one nonnegative integer epoch per pose')
        if selected_epoch is None and trajectory_epochs:
            selected_epoch=trajectory_epochs[-1]
        poses=poses[np.asarray(trajectory_epochs)==selected_epoch]
    elif selected_epoch is not None:
        # Epoch metadata is missing; overlaying these poses on a known map would guess an alignment.
        poses=np.empty((0,3))
    if len(poses):figure.add_trace(go.Scatter3d(x=poses[:,0],y=poses[:,1],z=poses[:,2],mode='lines+markers',
        name=f'pose epoch {selected_epoch} (unverified)' if selected_epoch is not None else 'pose epoch unknown (unverified)'),row=2,col=1)
    if len(occupied):figure.add_trace(go.Scatter3d(x=occupied[:,0],y=occupied[:,1],z=occupied[:,2],mode='markers',marker={'size':2},name='OctoMap CPU'),row=2,col=1)
    figure.add_trace(go.Scatter(x=[r['sequence'] for r in rows],y=[r['total_ms'] for r in rows],
        text=[f"{r['decision']}; residual={r['residual_px']}; reason={r['reason']}" for r in rows],
        mode='lines+markers',name='host processing ms'),row=2,col=3)
    for col in (1,2,3):figure.update_yaxes(autorange='reversed',row=1,col=col)
    figure.update_layout(title=title+' | CPU on this host | no accuracy claim',height=850,
        scene={'aspectmode':'data'},template='plotly_white')
    if selected_epoch is not None:
        figure.add_annotation(text=f'3D epoch {selected_epoch}; other epochs hidden without an alignment',
                              x=.5,y=.48,xref='paper',yref='paper',showarrow=False)
    return figure


def render(path, frames, depths, rows, occupied, trajectory=None,
           title='T265 Reborn — offline replay', trajectory_epochs=None, map_epoch=None):
    figure=build_figure(frames,depths,rows,occupied,trajectory,title,trajectory_epochs,map_epoch)
    figure.write_html(str(path),include_plotlyjs=True,full_html=True,auto_open=False,
                      config={'displaylogo':False,'toImageButtonOptions':{'format':'png'}})
    return Path(path).stat().st_size
